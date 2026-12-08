import copy
import json
import unittest
from pathlib import Path
from scripts.value_popmart import scenario_value, evaluate, fundamental_detail, render


class PopMartValuationTests(unittest.TestCase):
    def setUp(self):
        self.inputs=json.loads(Path('data/companies/09992/valuation-inputs.json').read_text())
        self.profile=json.loads(Path('data/companies/09992/profile.json').read_text())

    def test_decline_does_not_invent_capital_release(self):
        bear=self.inputs['scenarios'][0]
        row=scenario_value(self.inputs,bear)
        self.assertLess(row['projection'][0]['revenue_cny'],bear['annual_revenue_anchor_cny'])
        self.assertEqual(row['projection'][0]['reinvestment_cny'],0)
        self.assertEqual(row['projection'][0]['fcff_cny'],row['projection'][0]['nopat_cny'])

    def test_cash_bridge_and_fx_are_applied_once(self):
        a=self.inputs['scenarios'][1]
        first=scenario_value(self.inputs,a)
        changed=copy.deepcopy(self.inputs)
        changed['equity_bridge']['cash_equivalents_cny']+=1e9
        second=scenario_value(changed,a)
        self.assertEqual(first['enterprise_value_cny'],second['enterprise_value_cny'])
        self.assertAlmostEqual(second['equity_value_cny']-first['equity_value_cny'],1e9,delta=.001)
        self.assertAlmostEqual(first['value_per_share_hkd']*self.inputs['share_count_proxy']*self.inputs['cny_per_hkd_assumption'],first['equity_value_cny'],delta=.001)

    def test_historical_cash_proxy_includes_lease_and_consolidated_profit(self):
        result=evaluate(self.inputs,self.profile)
        row=result['historical_cashflow'][1]
        self.assertAlmostEqual(row['cfo_less_capex_and_lease_proxy_rmb_million'],2410.296)
        self.assertAlmostEqual(row['cfo_to_consolidated_profit'],3637.324/5100.310)
        self.assertAlmostEqual(result['ttm_parent_profit_through_2026_06_30_cny'],13239705000,delta=.001)

    def test_overseas_and_earnings_bridges_reconcile(self):
        original=copy.deepcopy(self.profile)
        detail=fundamental_detail(self.profile)
        for rows in (detail['overseas_regions'],detail['overseas_channels']):
            self.assertAlmostEqual(sum(r['change_rmb_million'] for r in rows),-621.052)
        online=next(r for r in detail['overseas_channels'] if r['name']=='online')
        self.assertAlmostEqual(online['growth_yoy'],1433.325/2560.742-1)
        self.assertAlmostEqual(sum(r['contribution_rmb_million'] for r in detail['operating_profit_bridge']),681.005)
        self.assertAlmostEqual(sum(r['contribution_rmb_million'] for r in detail['parent_profit_bridge']),464.016)
        self.assertAlmostEqual(detail['fx_comparison']['adverse_change_rmb_million'],840.4)
        self.assertAlmostEqual(detail['fx_comparison']['operating_profit_ex_fx_growth'],7445.016/5923.611-1)
        self.assertEqual(self.profile,original)

    def test_bad_breakdown_is_rejected_and_detail_is_visible(self):
        self.profile['overseas_channels_2026H1']['online']['revenue']+=1
        with self.assertRaises(ValueError):
            fundamental_detail(self.profile)
        self.profile['overseas_channels_2026H1']['online']['revenue']-=1
        result=evaluate(self.inputs,self.profile)
        report=render(self.inputs,self.profile,result)
        self.assertIn('海外线上',report)
        self.assertIn('25.7%',report)
        self.assertIn('8.40',report)
