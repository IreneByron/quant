import unittest
from quant.share_classes import allocate_ah, observed_ah_ratio


class ShareClassTests(unittest.TestCase):
    def test_equity_reconciles_with_discount_or_premium(self):
        for ratio in (.7, 1, 1.2):
            result = allocate_ah(1000, 70, 30, .85, ratio)
            self.assertAlmostEqual(result['recombined_equity_cny'], 1000)
            self.assertAlmostEqual(result['h_value_per_share_hkd'] * .85 / result['a_value_per_share_cny'], ratio)
        neutral = allocate_ah(1000, 70, 30, .85, 1)
        self.assertAlmostEqual(neutral['a_value_per_share_cny'], 10)
        self.assertAlmostEqual(neutral['h_value_per_share_hkd'], 10/.85)

    def test_discount_and_premium_have_different_denominators(self):
        observed = observed_ah_ratio(dict(a_date='2026-12-04', h_date='2026-12-04', fx_date='2026-12-04', a_price_cny=24.05, h_price_hkd=24.56, cny_per_hkd=.85596))
        self.assertAlmostEqual(observed['h_discount_to_a'], .12588866528066534)
        self.assertAlmostEqual((1-observed['h_discount_to_a']) * (1+observed['a_premium_to_h']), 1)

    def test_reject_mixed_dates_and_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, 'same date'):
            observed_ah_ratio(dict(a_date='2026-12-04', h_date='2026-12-07', fx_date='2026-12-04', a_price_cny=24, h_price_hkd=25, cny_per_hkd=.85))
        for invalid in (0, -1, float('nan')):
            with self.assertRaises(ValueError):
                allocate_ah(1000, 70, 30, .85, invalid)

    def test_discount_widens_h_reference_falls_without_changing_total(self):
        tight = allocate_ah(1000, 70, 30, .85, .9)
        wide = allocate_ah(1000, 70, 30, .85, .8)
        self.assertLess(wide['h_value_per_share_hkd'], tight['h_value_per_share_hkd'])
        self.assertEqual(wide['recombined_equity_cny'], tight['recombined_equity_cny'])
