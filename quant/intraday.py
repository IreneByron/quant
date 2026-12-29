"""Single-instrument intraday research with explicit session boundaries."""
import csv
import json
from datetime import datetime
from pathlib import Path

from .core import metrics, parse_ohlcv, step


def read_sessions(path):
    sessions = []
    previous = None
    with open(path, newline='') as source:
        reader = csv.DictReader(source)
        required = {'timestamp', 'session', 'last_bar', 'open', 'high', 'low', 'close', 'volume'}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError('Missing intraday CSV columns: ' + ', '.join(sorted(required)))
        for row in reader:
            stamp = datetime.fromisoformat(row['timestamp'].replace('Z', '+00:00'))
            if stamp.utcoffset() is None or (previous is not None and stamp <= previous):
                raise ValueError('Timestamps must include offsets and increase strictly')
            session = stamp.date().isoformat()
            if row['session'] != session or row['last_bar'] not in ('0', '1'):
                raise ValueError('Invalid session or last_bar at ' + row['timestamp'])
            if not sessions or sessions[-1][0] != session:
                if sessions and (session <= sessions[-1][0] or not sessions[-1][1][-1]['last_bar']):
                    raise ValueError('Sessions must increase and end with a marked last bar')
                sessions.append((session, []))
            bars = sessions[-1][1]
            if bars and bars[-1]['last_bar']:
                raise ValueError('Unexpected bar after session end at ' + row['timestamp'])
            bars.append(dict(date=row['timestamp'], last_bar=row['last_bar'] == '1',
                             **parse_ohlcv(row, row['timestamp'])))
            previous = stamp
    if not sessions or not sessions[-1][1][-1]['last_bar']:
        raise ValueError('Input must contain complete sessions')
    return sessions


def backtest_sessions(sessions, cfg):
    cfg.validate()
    if not any(len(bars) > cfg.slow + 1 for _, bars in sessions):
        raise ValueError('At least one session needs slow + 2 bars for entry and exit')
    cash, trades, curve, daily = cfg.cash, [], [], []
    for session, bars in sessions:
        shares = 0
        for index, bar in enumerate(bars):
            trade = None
            if bar['last_bar']:
                if shares:
                    price = bar['open'] * (1 - cfg.slippage_bps / 10000)
                    fee = shares * price * cfg.fee_bps / 10000
                    cash += shares * price - fee
                    trade = dict(date=bar['date'], side='SELL', quantity=shares,
                                 price=price, fee=fee, reason='session_exit')
                    shares = 0
            else:
                cash, shares, trade = step(bars, index, cash, shares, cfg)
                if trade:
                    trade['reason'] = 'signal'
            if trade:
                trades.append(trade)
            curve.append(dict(timestamp=bar['date'], session=session, cash=cash,
                              shares=shares, equity=cash + shares * bar['close']))
        daily.append(dict(equity=cash))

    summary = metrics(daily, cfg.cash)
    summary['sessions'] = summary.pop('bars')
    summary['bars'] = len(curve)
    summary['fills'] = len(trades)
    summary['fees'] = sum(trade['fee'] for trade in trades)
    return dict(metrics=summary, trades=trades, curve=curve)


def export_intraday(result, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'summary.json').write_text(json.dumps(result['metrics'], indent=2) + '\n')
    for name, fields in [
        ('curve', ['timestamp', 'session', 'cash', 'shares', 'equity']),
        ('trades', ['date', 'side', 'quantity', 'price', 'fee', 'reason']),
    ]:
        with (directory / (name + '.csv')).open('w', newline='') as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            writer.writerows(result[name])
