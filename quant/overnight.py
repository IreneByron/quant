"""每日预先决定收盘买入，下一交易日开盘清仓。仅模拟完整隔夜区间。

python3 -m quant.overnight --data data/demo.csv --output output/overnight
日线收盘和开盘是成交参考价，假设可按预算分配整数股并全部成交。
输入须覆盖连续交易日，价格口径一致。未模拟停牌、分红或拆股。
"""
import argparse
import csv
import json
from pathlib import Path

from .core import Config, metrics, read_bars


def backtest_overnight(bars, cfg):
    cfg.validate()
    if len(bars) < 2:
        raise ValueError('Need at least two daily bars')
    cash = cfg.cash
    fee = cfg.fee_bps / 10000
    slip = cfg.slippage_bps / 10000
    nights = []
    for today, tomorrow in zip(bars, bars[1:]):
        close = today['close']
        buy = close * (1 + slip)
        # 按收盘成交价模拟预算分配，不用次日价格决定买入数量。
        qty = int(min(cash * cfg.allocation / buy, cash / (buy * (1 + fee))))
        opening = tomorrow['open']
        sell = opening * (1 - slip)
        gross = qty * (opening - close)
        fees = qty * (buy + sell) * fee
        slippage = qty * (close + opening) * slip
        pnl = gross - fees - slippage
        cash += pnl
        nights.append(dict(entry_date=today['date'], exit_date=tomorrow['date'],
                           quantity=qty, close=close, open=opening,
                           buy_price=buy if qty else None, sell_price=sell if qty else None,
                           gross_pnl=gross, fees=fees, slippage=slippage,
                           net_pnl=pnl, equity=cash))
    # 每次开盘清仓后的净值，包含因资金不足而空仓的区间。
    summary = metrics(nights, cfg.cash)
    summary.update(round_trips=sum(n['quantity'] > 0 for n in nights),
                   net_pnl=cash - cfg.cash)
    for key in ('gross_pnl', 'fees', 'slippage'):
        summary[key] = sum(n[key] for n in nights)
    return summary, nights


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', default='data/demo.csv')
    parser.add_argument('--output', type=Path, default=Path('output/overnight'))
    parser.add_argument('--cash', type=float, default=Config.cash)
    parser.add_argument('--allocation', type=float, default=Config.allocation)
    parser.add_argument('--fee-bps', type=float, default=Config.fee_bps)
    parser.add_argument('--slippage-bps', type=float, default=Config.slippage_bps)
    args = parser.parse_args()
    cfg = Config(cash=args.cash, allocation=args.allocation,
                 fee_bps=args.fee_bps, slippage_bps=args.slippage_bps)
    try:
        summary, nights = backtest_overnight(read_bars(args.data), cfg)
        args.output.mkdir(parents=True, exist_ok=True)
        with (args.output / 'nights.csv').open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(nights[0]))
            writer.writeheader()
            writer.writerows(nights)
        report = json.dumps(summary, indent=2)
        (args.output / 'summary.json').write_text(report + '\n')
        print(report)
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
