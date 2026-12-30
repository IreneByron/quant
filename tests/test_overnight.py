import unittest

from quant.core import Config
from quant.overnight import backtest_overnight


class OvernightTests(unittest.TestCase):
    bars = [dict(date='2020-01-03', close=100),
            dict(date='2020-01-06', open=110, close=120),
            dict(date='2020-01-07', open=90)]

    def test_weekend_and_reinvestment(self):
        cfg = Config(cash=1000, allocation=1, fee_bps=0, slippage_bps=0)
        summary, rows = backtest_overnight(self.bars, cfg)
        self.assertEqual([r['quantity'] for r in rows], [10, 9])
        self.assertEqual(summary['final_equity'], 830)
        self.assertEqual(summary['round_trips'], 2)

    def test_two_sided_costs_and_cash_limit(self):
        cfg = Config(cash=1010, allocation=1, fee_bps=100, slippage_bps=100)
        summary, rows = backtest_overnight(self.bars[:2], cfg)
        self.assertEqual(rows[0]['quantity'], 9)
        self.assertAlmostEqual(summary['net_pnl'], 9 * (108.9 * .99 - 101 * 1.01))

    def test_no_entry(self):
        summary, _ = backtest_overnight(self.bars, Config(cash=1))
        self.assertEqual(summary['round_trips'], 0)
        self.assertEqual(summary['final_equity'], 1)
        with self.assertRaises(ValueError):
            backtest_overnight(self.bars[:1], Config())
