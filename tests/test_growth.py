import copy
import json
import unittest
from pathlib import Path
from quant.growth import estimate


class GrowthValuationTests(unittest.TestCase):
    def setUp(self):
        self.inputs=json.loads(Path('data/companies/NVDA/valuation-inputs.json').read_text())

    def test_constant_business_reduces_to_perpetuity(self):
        a=self.inputs
        a['anchor'].update(quarter_revenue_guide_usd=25,quarter_weeks=13)
        a['share_count_proxy']['value']=10
        a['equity_bridge'].update(cash_usd=20,marketable_debt_securities_usd=0,
            marketable_equity_usd=0,nonmarketable_securities_usd=0,debt_usd=0,operating_cash_reserve_usd=0)
        a['scenarios']=[dict(name='base',revenue_growth=[0],gaap_operating_margins=[1],
            discount_rate=.1,terminal_growth=0,tax_rate=.1,incremental_sales_to_capital=3,terminal_roic=.2)]
        a['pe_crosscheck']['net_interest_expense_pretax_usd']=0
        row=estimate(a)['scenarios'][0]
        self.assertAlmostEqual(row['enterprise_value_usd'],90/.1)
        self.assertAlmostEqual(row['value_per_share_usd'],92)

    def test_extra_week_not_misannualised_and_no_mutation(self):
        before=copy.deepcopy(self.inputs)
        output=estimate(self.inputs)
        self.assertAlmostEqual(output['normalised_52_week_revenue_runrate_usd'],130e9/14*52)
        self.assertEqual(self.inputs,before)
        self.assertLess(output['normalised_52_week_revenue_runrate_usd'],130e9*4)

    def test_reinvestment_and_terminal_cost_of_growth(self):
        output=estimate(self.inputs)
        base=output['scenarios'][1]
        self.assertGreater(base['projection'][0]['net_reinvestment_usd'],0)
        assumption=base['assumptions']
        terminal_fcff=base['projection'][-1]['nopat_usd']*(1+assumption['terminal_growth'])*(1-assumption['terminal_growth']/assumption['terminal_roic'])
        self.assertAlmostEqual(base['terminal_pv_usd'],terminal_fcff/(assumption['discount_rate']-assumption['terminal_growth'])/(1+assumption['discount_rate'])**5,delta=.001)
        self.assertLess(base['projection'][0]['fcff_usd'],base['projection'][0]['nopat_usd'])

    def test_equity_bridge_and_discount_monotonicity(self):
        first=estimate(self.inputs)
        self.inputs['equity_bridge']['cash_usd']+=1e9
        second=estimate(self.inputs)
        for old,new in zip(first['scenarios'],second['scenarios']):
            self.assertAlmostEqual(new['equity_value_usd']-old['equity_value_usd'],1e9,delta=.001)
            self.assertEqual(new['enterprise_value_usd'],old['enterprise_value_usd'])
        rows=[r for r in first['dcf_sensitivity'] if r['terminal_growth']==.03]
        self.assertGreater(rows[0]['value_per_share_usd'],rows[-1]['value_per_share_usd'])

    def test_invalid_terminal_assumptions_rejected(self):
        self.inputs['scenarios'][0]['terminal_growth']=.13
        with self.assertRaises(ValueError):
            estimate(self.inputs)

    def test_annual_anchor_avoids_peak_quarter_annualisation(self):
        self.inputs['anchor'] = {'annual_revenue_usd': 100}
        result = estimate(self.inputs)
        self.assertEqual(result['normalised_52_week_revenue_runrate_usd'], 100)
        base = next(r for r in result['scenarios'] if r['name'] == 'base')
        self.assertAlmostEqual(base['projection'][0]['revenue_usd'], 100 * (1 + self.inputs['scenarios'][1]['revenue_growth'][0]))
        self.inputs['anchor']['annual_revenue_usd'] = -1
        with self.assertRaises(ValueError):
            estimate(self.inputs)

    def test_other_claims_reduce_equity_without_changing_operations(self):
        before = estimate(self.inputs)
        self.inputs['equity_bridge']['other_equity_claims_usd'] = 1e9
        after = estimate(self.inputs)
        for a, b in zip(before['scenarios'], after['scenarios']):
            self.assertEqual(a['enterprise_value_usd'], b['enterprise_value_usd'])
            self.assertAlmostEqual(a['equity_value_usd'] - b['equity_value_usd'], 1e9, delta=.001)
