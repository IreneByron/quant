import copy
import json
import unittest
from pathlib import Path
from quant.mining import estimate


class MiningValuationTests(unittest.TestCase):
    def setUp(self):
        self.inputs = json.loads(Path('data/companies/02899/valuation-inputs.json').read_text())

    def test_zero_shocks_preserve_earnings_anchor(self):
        self.inputs.pop('benchmark_mapping', None)
        self.inputs['scenarios'] = [dict(name='base', gold_realized_price_change=0,
            copper_realized_price_change=0, sales_volume_change=0, unit_cost_change=0, pe=12)]
        result = estimate(self.inputs)
        row = result['scenarios'][0]
        self.assertEqual(row['gross_profit_delta_cny'], 0)
        self.assertAlmostEqual(row['normalised_parent_profit_cny'], 55842395338 * 4/3)
        self.assertAlmostEqual(row['equity_value_cny'], row['normalised_parent_profit_cny'] * 12)

    def test_price_monotonicity_and_dilution_stress(self):
        original = estimate(self.inputs)
        stressed = copy.deepcopy(self.inputs)
        stressed['benchmark_mapping']['gold']['price_cny_per_unit'] *= .9
        lower = estimate(stressed)
        self.assertLess(lower['scenarios'][1]['equity_value_cny'], original['scenarios'][1]['equity_value_cny'])
        for row in original['scenarios']:
            self.assertLess(row['dilution_stress_value_per_share_hkd'], row['basic_value_per_share_hkd'])

    def test_debt_not_deducted_twice_from_pe_equity(self):
        first = estimate(self.inputs)
        self.inputs['debt_snapshot']['cash_equivalents_cny'] = 0
        second = estimate(self.inputs)
        self.assertNotEqual(first['net_debt_proxy_cny'], second['net_debt_proxy_cny'])
        self.assertEqual(first['scenarios'], second['scenarios'])

    def test_benchmark_mapping_units_and_no_mutation(self):
        from quant.mining import map_benchmark_prices
        before = copy.deepcopy(self.inputs)
        mapped = map_benchmark_prices(self.inputs)
        self.assertEqual(self.inputs, before)
        weighted = sum(p['quantity'] * p['unit_price_cny'] for p in self.inputs['products'] if p['commodity'] == 'gold') / sum(p['quantity'] for p in self.inputs['products'] if p['commodity'] == 'gold')
        self.assertAlmostEqual(mapped['scenarios'][1]['gold_realized_price_change'], 790.02 / weighted - 1)
        self.inputs['benchmark_mapping']['gold']['unit'] = 'kg'
        with self.assertRaisesRegex(ValueError, 'units must match'):
            estimate(self.inputs)

    def test_report_updates_with_new_result(self):
        from quant.mining import report
        result = estimate(self.inputs)
        page = report(result, self.inputs)
        self.assertIn('7,726', page)
        self.assertNotIn('8,173', page)
        self.assertIn('6,439', page)
        self.assertIn('2026-12-07', page)

    def test_ah_does_not_change_earnings_or_total_value(self):
        with_ah = estimate(self.inputs)
        self.inputs.pop('ah_pricing', None)
        without_ah = estimate(self.inputs)
        for adjusted, neutral in zip(with_ah['scenarios'], without_ah['scenarios']):
            self.assertEqual(adjusted['equity_value_cny'], neutral['equity_value_cny'])
            self.assertEqual(adjusted['normalised_parent_profit_cny'], neutral['normalised_parent_profit_cny'])
            self.assertAlmostEqual(adjusted['ah_basic']['recombined_equity_cny'], adjusted['equity_value_cny'], delta=.001)
            self.assertAlmostEqual(adjusted['ah_dilution_stress']['recombined_equity_cny'], adjusted['equity_value_cny'], delta=.001)
            self.assertLess(adjusted['ah_dilution_stress']['h_value_per_share_hkd'], adjusted['dilution_stress_value_per_share_hkd'])
