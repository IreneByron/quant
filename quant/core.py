import csv
import hashlib
import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from statistics import mean, stdev


@dataclass(frozen=True)
class Config:
    fast: int = 20
    slow: int = 60
    cash: float = 100000
    allocation: float = 0.9
    fee_bps: float = 1
    slippage_bps: float = 5

    def validate(self):
        if not 0 < self.fast < self.slow:
            raise ValueError('Require 0 < fast < slow')
        if not all(math.isfinite(x) for x in (self.cash, self.allocation, self.fee_bps, self.slippage_bps)):
            raise ValueError('Parameters must be finite')
        if self.cash <= 0 or not 0 < self.allocation <= 1 or not 0 <= self.fee_bps < 10000 or not 0 <= self.slippage_bps < 10000:
            raise ValueError('Invalid cash, allocation or costs')


def parse_ohlcv(row, label):
    values = {k: float(row[k]) for k in ('open', 'high', 'low', 'close', 'volume')}
    if not all(math.isfinite(v) for v in values.values()):
        raise ValueError('Non-finite data: ' + label)
    o, h, l, c, v = (values[k] for k in ('open', 'high', 'low', 'close', 'volume'))
    if min(o, h, l, c) <= 0 or v < 0 or not l <= min(o, c) <= max(o, c) <= h:
        raise ValueError('Invalid OHLCV: ' + label)
    return values


def read_bars(path):
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    bars = []
    for row in rows:
        d = date.fromisoformat(row['date']).isoformat()
        values = parse_ohlcv(row, d)
        if bars and d <= bars[-1]['date']:
            raise ValueError('Dates must be unique and increasing')
        bars.append(dict(date=d, **values))
    if not bars:
        raise ValueError('Empty data')
    return bars


def step(bars, index, cash, shares, cfg):
    # Only prior closes are visible when executing at today's open.
    history = [b['close'] for b in bars[max(0, index - cfg.slow):index]]
    trade = None
    if len(history) == cfg.slow:
        bullish = mean(history[-cfg.fast:]) > mean(history)
        o = bars[index]['open']
        # Enter/exit on regime changes; do not rebalance daily.
        target = shares
        if bullish and shares == 0:
            equity = cash
            buy_price = o * (1 + cfg.slippage_bps / 10000)
            target = int(min(equity * cfg.allocation / buy_price,
                             cash / (buy_price * (1 + cfg.fee_bps / 10000))))
        elif not bullish:
            target = 0
        delta = target - shares
        if delta:
            price = o * (1 + (1 if delta > 0 else -1) * cfg.slippage_bps / 10000)
            fee = abs(delta) * price * cfg.fee_bps / 10000
            cash -= delta * price + fee
            shares = target
            trade = dict(date=bars[index]['date'], side='BUY' if delta > 0 else 'SELL',
                         quantity=abs(delta), price=price, fee=fee)
    return cash, shares, trade


def metrics(curve, initial):
    values = [initial] + [r['equity'] for r in curve]
    returns = [b / a - 1 for a, b in zip(values, values[1:])]
    peak, drawdown = initial, 0
    for value in values:
        peak = max(peak, value)
        drawdown = min(drawdown, value / peak - 1)
    return dict(total_return=values[-1] / initial - 1,
                max_drawdown=drawdown,
                sharpe=(mean(returns) / stdev(returns) * math.sqrt(252)
                        if len(returns) > 1 and stdev(returns) else 0),
                final_equity=values[-1], bars=len(curve))


def backtest(bars, cfg):
    cfg.validate()
    if len(bars) <= cfg.slow:
        raise ValueError('Need more bars than slow window')
    cash, shares, trades, curve = cfg.cash, 0, [], []
    for i, bar in enumerate(bars):
        cash, shares, trade = step(bars, i, cash, shares, cfg)
        if trade:
            trades.append(trade)
        curve.append(dict(date=bar['date'], cash=cash, shares=shares,
                          equity=cash + shares * bar['close'],
                          benchmark=cfg.cash * bar['close'] / bars[0]['close']))
    return dict(metrics=metrics(curve, cfg.cash), trades=trades, curve=curve)


def paper(bars, cfg, db_path, symbol):
    """Transactional incremental daily replay; each session is processed once."""
    cfg.validate()
    fingerprint = json.dumps(dict(config=asdict(cfg), symbol=symbol), sort_keys=True)
    with sqlite3.connect(db_path, timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS sessions (date TEXT PRIMARY KEY, bar TEXT, cash REAL, shares INTEGER, equity REAL, trade TEXT)')
        db.execute('BEGIN IMMEDIATE')
        old = db.execute("SELECT value FROM meta WHERE key='config'").fetchone()
        if old and old[0] != fingerprint:
            raise ValueError('Account parameters changed; use a new database')
        db.execute("INSERT OR IGNORE INTO meta VALUES ('config', ?)", (fingerprint,))
        stored = db.execute('SELECT date, bar, cash, shares FROM sessions ORDER BY date').fetchall()
        if len(stored) > len(bars):
            raise ValueError('Input omits processed history')
        for i, row in enumerate(stored):
            if row[0] != bars[i]['date'] or row[1] != json.dumps(bars[i], sort_keys=True):
                raise ValueError('Processed history changed; use a new database')
        cash, shares = (stored[-1][2], stored[-1][3]) if stored else (cfg.cash, 0)
        added = 0
        for i in range(len(stored), len(bars)):
            cash, shares, trade = step(bars, i, cash, shares, cfg)
            bar = bars[i]
            db.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)',
                       (bar['date'], json.dumps(bar, sort_keys=True), cash, shares,
                        cash + shares * bar['close'], json.dumps(trade)))
            added += 1
        return dict(symbol=symbol, processed=added, as_of=bars[-1]['date'], cash=cash,
                    shares=shares, equity=cash + shares * bars[-1]['close'])


def export(result, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'summary.json').write_text(json.dumps(result['metrics'], indent=2))
    for name, fields in [('curve', ['date', 'cash', 'shares', 'equity', 'benchmark']),
                         ('trades', ['date', 'side', 'quantity', 'price', 'fee'])]:
        with (directory / (name + '.csv')).open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(result[name])
    curve = result['curve']
    vals = [r[k] for r in curve for k in ('equity', 'benchmark')]
    lo, hi = min(vals), max(vals)
    def points(key):
        return ' '.join(f'{30 + i * 940 / max(1, len(curve)-1):.2f},{270 - (r[key]-lo) * 230 / max(1,hi-lo):.2f}' for i,r in enumerate(curve))
    html = '<meta charset="utf-8"><title>Quant report</title><body style="font-family:system-ui;max-width:1000px;margin:40px auto"><h1>日线策略回测</h1><p>蓝色：策略；灰色：买入持有基准。收益为模拟结果。</p>'
    html += '<pre>' + json.dumps(result['metrics'], indent=2) + '</pre>'
    html += '<svg viewBox="0 0 1000 300" style="width:100%;background:#f4f6fa">'
    for key, color in [('benchmark', '#999'), ('equity', '#2563eb')]:
        html += f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{points(key)}"/>'
    (directory / 'report.html').write_text(html + '</svg></body>')
