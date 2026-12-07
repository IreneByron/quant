import unittest
from quant.valuation import dcf

class ValuationTests(unittest.TestCase):
    def assumptions(self):
        return dict(valuation_date='2026-06-30', cashflow_currency='CNY',
                    fcff=[-100,110], discount_rate=.1, terminal_growth=0,
                    net_equity_bridge_cny=20, rationale='Test only')

    def test_discount_losses_and_equity_bridge(self):
        result = dcf(self.assumptions())
        self.assertAlmostEqual(result['equity_value'], -100/1.1 + 110/1.1**2 + 1100/1.1**2 + 20)

    def test_invalid_terminal_and_missing_fx(self):
        a = self.assumptions()
        a['terminal_growth'] = .1
        with self.assertRaises(ValueError):
            dcf(a)
        a = self.assumptions()
        a['diluted_shares'] = 100
        with self.assertRaises(ValueError):
            dcf(a)

    def test_fx_direction(self):
        a = self.assumptions()
        a.update(diluted_shares=100, hkd_per_cny=1.1)
        r = dcf(a)
        self.assertAlmostEqual(r['scenario_value_per_share_hkd'], r['equity_value'] * 1.1 / 100)

class CompanyDiagnosisTests(unittest.TestCase):
    def test_mining_cashflow_uses_consolidated_profit(self):
        import json
        from pathlib import Path
        from quant.valuation import diagnose
        profile = json.loads(Path('data/companies/02899/profile.json').read_text())
        result = diagnose(profile)
        self.assertAlmostEqual(result['operating_cashflow_to_consolidated_profit'], 84276321162 / 73510760776)
        self.assertEqual(result['operating_cashflow_less_capex_proxy_cny'], 65306703312)
        self.assertNotIn('rd_to_revenue', result)

    def test_reject_incomparable_periods(self):
        import json
        from pathlib import Path
        from quant.valuation import diagnose
        profile = json.loads(Path('data/companies/02899/profile.json').read_text())
        for fact in profile['financials']:
            if fact['period_end'] == '2025-09-30':
                fact['period_end'] = '2025-06-30'
        with self.assertRaisesRegex(ValueError, 'matching month/day'):
            diagnose(profile)
