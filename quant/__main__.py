import argparse
import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path
from .core import Config, backtest, export, paper, read_bars
from .intraday import backtest_sessions, export_intraday, read_sessions


def main():
    parser = argparse.ArgumentParser(description='Stock strategy research and local paper replay')
    parser.add_argument('command', choices=['demo-data', 'backtest', 'paper', 'intraday'])
    parser.add_argument('--data', default=None)
    parser.add_argument('--output', default=None)
    parser.add_argument('--db', default='paper.sqlite')
    parser.add_argument('--symbol', default='DEMO')
    parser.add_argument('--fast', type=int, default=20)
    parser.add_argument('--slow', type=int, default=60)
    parser.add_argument('--cash', type=float, default=100000)
    parser.add_argument('--allocation', type=float, default=0.9)
    parser.add_argument('--fee-bps', type=float, default=1)
    parser.add_argument('--slippage-bps', type=float, default=5)
    args = parser.parse_args()
    try:
        if args.command == 'demo-data':
            path = Path(args.data or 'data/demo.csv')
            path.parent.mkdir(parents=True, exist_ok=True)
            rng, price, day = random.Random(42), 100, date(2020, 1, 1)
            with path.open('w', newline='') as f:
                w = csv.writer(f)
                w.writerow(['date', 'open', 'high', 'low', 'close', 'volume'])
                for i in range(1100):
                    day += timedelta(days=1)
                    if day.weekday() >= 5:
                        continue
                    o = price * math.exp(rng.gauss(0, .004))
                    price = o * math.exp(.0002 + .003 * math.sin(i/60) + rng.gauss(0,.012))
                    w.writerow([day.isoformat(), round(o,4), round(max(o,price)*1.01,4), round(min(o,price)*.99,4), round(price,4), 1000000])
            print('Synthetic demo data: ' + str(path))
            return
        cfg = Config(args.fast, args.slow, args.cash, args.allocation, args.fee_bps, args.slippage_bps)
        if args.command == 'intraday':
            if not args.data:
                raise ValueError('intraday requires --data')
            result = backtest_sessions(read_sessions(args.data), cfg)
            export_intraday(result, args.output or 'output/intraday')
            print(json.dumps(result['metrics'], indent=2))
            return
        bars = read_bars(args.data or 'data/demo.csv')
        if args.command == 'backtest':
            result = backtest(bars, cfg)
            export(result, args.output or 'output')
            print(json.dumps(result['metrics'], indent=2))
        else:
            print(json.dumps(paper(bars, cfg, args.db, args.symbol), indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, 'Error: ' + str(exc) + '\n')

if __name__ == '__main__':
    main()
