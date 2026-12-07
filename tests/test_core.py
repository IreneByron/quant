import tempfile
import unittest
from pathlib import Path
from quant.core import Config, backtest, paper, step


def bars():
    return [dict(date=f'2024-01-{i+1:02d}', open=float(p), high=float(p+1), low=float(p-1), close=float(p), volume=100) for i,p in enumerate([10,11,12,13,14,13,12,11])]


class EngineTests(unittest.TestCase):
    def test_next_open_and_no_future_close(self):
        data = bars()
        cfg = Config(fast=1, slow=3)
        cash, shares, trade = step(data, 3, cfg.cash, 0, cfg)
        self.assertEqual(trade['date'], '2024-01-04')
        self.assertAlmostEqual(trade['price'], 13 * 1.0005)
        data[3]['close'] = 1
        self.assertEqual((cash, shares, trade), step(data, 3, cfg.cash, 0, cfg))
        self.assertIsNone(step(data, 2, cfg.cash, 0, cfg)[2])

    def test_cash_and_exit_costs(self):
        cfg = Config(fast=1, slow=3, allocation=1, fee_bps=100)
        result = backtest(bars(), cfg)
        self.assertTrue(all(row['cash'] >= -1e-8 for row in result['curve']))
        self.assertEqual([t['side'] for t in result['trades']], ['BUY','SELL'])
        self.assertTrue(all(t['fee'] > 0 for t in result['trades']))

    def test_resume_idempotence_and_changed_history(self):
        cfg = Config(fast=1, slow=3)
        data = bars()
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / 'paper.sqlite')
            paper(data[:4], cfg, db, 'TEST')
            result = paper(data, cfg, db, 'TEST')
            self.assertEqual(result['processed'], 4)
            self.assertEqual(paper(data, cfg, db, 'TEST')['processed'], 0)
            self.assertAlmostEqual(result['equity'], backtest(data,cfg)['metrics']['final_equity'])
            data[0]['close'] += 1
            with self.assertRaises(ValueError):
                paper(data, cfg, db, 'TEST')

if __name__ == '__main__':
    unittest.main()
