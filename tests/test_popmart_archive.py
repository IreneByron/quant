import copy
import json
import unittest
from pathlib import Path
from scripts.archive_popmart_financials import numeric_rows,parse_number,validate_statements,coverage

BASE=Path('data/companies/09992/financials')


class PopMartArchiveTests(unittest.TestCase):
    def test_sign_percent_dash_and_note_reference_are_distinct(self):
        self.assertEqual(parse_number('(1,234)'),-1234)
        self.assertEqual(parse_number('12.5%'),.125)
        self.assertIsNone(parse_number('\u2013'))
        rows=numeric_rows('Revenue 5 2,513,471 1,683,434\n2020 2019\nTax (198,476) (100,972)')
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['numeric_values'],[5,2513471,1683434])
        self.assertEqual(rows[1]['numeric_values'],[-198476,-100972])

    def test_complete_periods_and_unpublished_periods_are_not_invented(self):
        manifest=json.loads((BASE/'manifest.json').read_text())
        self.assertEqual(len(manifest['documents']),35)
        self.assertEqual(sum(d['kind']=='annual_report' for d in manifest['documents']),6)
        self.assertEqual(sum(d['kind']=='interim_report' for d in manifest['documents']),6)
        self.assertEqual(sum(d['kind']=='quarterly_update' for d in manifest['documents']),11)
        self.assertTrue(all(d['published_at']<=manifest['as_of'] for d in manifest['documents']))
        c=coverage(manifest)
        self.assertFalse(next(r for r in c['years'] if r['year']==2026)['annual_report'])
        self.assertFalse(next(r for r in c['years'] if r['year']==2021)['q1_update'])
        for d in manifest['documents']:
            raw=json.loads((BASE/d['extracted_file']).read_text())
            self.assertEqual(raw['page_count'],len(raw['pages']))
            self.assertEqual(raw['source_sha256'],d['sha256'])
            self.assertTrue((BASE/d['local_pdf']).exists())

    def test_main_statements_reconcile_and_corruption_is_detected(self):
        data=json.loads((BASE/'main-statements.json').read_text())
        self.assertEqual(len(data['periods']),12)
        result=validate_statements(data)
        self.assertTrue(result['passed'])
        self.assertEqual(result['comparative_differences'],[])
        broken=copy.deepcopy(data)
        broken['periods'][0]['facts']['total_assets']['current_cny']+=1000
        self.assertFalse(validate_statements(broken)['passed'])

    def test_latest_period_and_listing_year_are_properly_scaled(self):
        data=json.loads((BASE/'main-statements.json').read_text())
        lookup={(p['year'],p['period']):p for p in data['periods']}
        latest=lookup[2026,'H1']['facts']
        self.assertEqual(latest['revenue']['current_cny'],17172921000)
        self.assertEqual(latest['operating_cashflow']['current_cny'],3637324000)
        self.assertEqual(latest['capex_ppe']['current_cny'],-673560000)
        self.assertEqual(lookup[2020,'FY']['facts']['parent_profit']['current_cny'],523505000)
        self.assertEqual(lookup[2026,'H1']['comparative_balance_date'],'2025-12-31')
        self.assertEqual(lookup[2026,'H1']['comparative_flow_period'],'2025-01-01/2025-06-30')
