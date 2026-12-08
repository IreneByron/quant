import copy
import hashlib
import json
import unittest
from pathlib import Path
from scripts.prepare_tcom_financials import build, analyse, validate


class TcomFinancialsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads(Path('data/companies/TCOM/financials/2026/tables.json').read_text())
        cls.tables={t['id']:t for t in cls.data['tables']}

    def test_coverage_includes_interim_ifrs_tables_and_no_invented_cashflow(self):
        self.assertEqual(len(self.data['tables']),20)
        self.assertEqual(sum(t['kind'].startswith('usgaap_ifrs') for t in self.data['tables']),4)
        self.assertEqual(self.data['cash_flow_availability']['q4'],'not_yet_reported')
        self.assertFalse(any(t['kind']=='cash_flow' for t in self.data['tables']))
        for source,meta in self.data['sources'].items():
            path=Path('data/companies/TCOM/financials/2026')/meta['local_pdf']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),meta['sha256'])

    def test_per_share_and_share_count_units_are_distinct(self):
        for key in ['q1_p11','q2_p10','q3_p11']:
            rows=self.tables[key]['rows']
            self.assertEqual([r['unit'] for r in rows[:6]],['per_share']*4+['shares']*2)
            self.assertIn('ordinary share',rows[0]['label'])
            self.assertIn('per ADS',rows[2]['label'])
        for key in ['q1_p12','q3_p12']:
            row=next(r for r in self.tables[key]['rows'] if r['label'].startswith('Weighted'))
            self.assertEqual(row['unit'],'shares')
        self.assertEqual(self.tables['q2_p12']['rows'][0]['unit'],'shares')

    def test_arithmetic_and_cross_release_validation(self):
        self.assertTrue(validate(self.data)['passed'])
        changed=copy.deepcopy(self.data)
        next(t for t in changed['tables'] if t['id']=='q3_p10')['rows'][0]['values'][2]+=1
        self.assertFalse(validate(changed)['passed'])

    def test_growth_uses_same_quarter_year_on_year(self):
        rows=analyse(self.data)['quarterly_summary']
        self.assertAlmostEqual(rows[0]['revenue_yoy'],16208/13830-1)
        self.assertAlmostEqual(rows[1]['revenue_yoy'],15663/14843-1)
        self.assertAlmostEqual(rows[2]['revenue_yoy'],19253/18338-1)
        self.assertGreater(rows[0]['revenue_yoy'],rows[1]['revenue_yoy'])
        self.assertGreater(rows[1]['revenue_yoy'],rows[2]['revenue_yoy'])
        self.assertEqual(rows[1]['operating_income_ex_reported_penalty'],3718)

    def test_dash_signs_and_penalty_disclosure_difference_are_preserved(self):
        r=next(r for r in self.tables['q3_p12']['rows'] if r['label'].startswith('Add: Anti-monopoly'))
        self.assertIsNone(r['values'][0])
        self.assertEqual(r['raw_values'][0],'\u2014')
        self.assertEqual(self.tables['q2_p9']['rows'][-1]['values'][2],-2458)
        p=analyse(self.data)['penalty']
        self.assertEqual(p['fine_rmb_million']+p['confiscated_gains_rmb_million'],5179)
        self.assertEqual(p['reported_expense_rmb_million']-5179,1)
        self.assertEqual(p['refund_hotel_security_deposits_rmb_million'],122)
