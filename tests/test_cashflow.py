import copy
import json
import unittest
from pathlib import Path
from quant.cashflow import reconcile_fcf
from quant.growth import estimate, report


class CashflowTests(unittest.TestCase):
    def setUp(self):
        self.inputs=json.loads(Path('data/companies/NVDA/valuation-inputs.json').read_text())
        self.period=self.inputs['historical_cashflows'][0]

    def test_reported_fcf_reconciliation_includes_asset_principal(self):
        result=reconcile_fcf(self.period)
        self.assertEqual(result['computed_fcf_usd'],43777e6)
        self.assertTrue(result['reconciles'])
        changed=copy.deepcopy(self.period)
        changed['asset_principal_payments_usd']=0
        self.assertFalse(reconcile_fcf(changed)['reconciles'])

    def test_sbc_and_strategic_spending_are_separate_proxies(self):
        result=reconcile_fcf(self.period)
        self.assertEqual(result['fcf_less_sbc_expense_proxy_usd'],41689e6)
        self.assertEqual(result['net_equity_investment_outflow_usd'],13443e6)
        self.assertEqual(result['fcf_less_net_equity_investments_and_acquisitions_usd'],27616e6)
        self.assertEqual(result['reported_fcf_usd'],43777e6)

    def test_missing_outflow_is_not_zero_and_negative_profit_ratio_not_misleading(self):
        changed=copy.deepcopy(self.period)
        changed.pop('asset_principal_payments_usd')
        with self.assertRaises(ValueError):
            reconcile_fcf(changed)
        changed=copy.deepcopy(self.period)
        changed['net_profit_usd']=-1
        self.assertIsNone(reconcile_fcf(changed)['cfo_to_net_profit'])
        changed.pop('equity_investment_sale_proceeds_usd')
        self.assertNotIn('fcf_less_net_equity_investments_and_acquisitions_usd',reconcile_fcf(changed))

    def test_diagnostics_do_not_double_subtract_sbc_from_dcf(self):
        with_history=estimate(self.inputs)
        without=copy.deepcopy(self.inputs)
        without.pop('historical_cashflows')
        self.assertEqual(with_history['scenarios'],estimate(without)['scenarios'])
        self.assertTrue(all(p['reconciles'] for p in with_history['cashflow_quality']['periods']))
        page=report(with_history,self.inputs)
        self.assertIn('437.77',page)
        self.assertIn('90.91',page)
        self.assertIn('毛利率指引下降的依据',page)
