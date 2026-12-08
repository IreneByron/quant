# coding: utf-8
"""Rebuild TCOM 2026 financial tables from checked-in PDF text, standard library only.
PDF text was extracted with pypdf layout mode; original PDFs remain authoritative.
"""
import hashlib
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'data/companies/TCOM/financials/2026'
SOURCES = {
    'q1': dict(url='https://www.hkexnews.hk/listedco/listconews/sehk/2026/0625/2026062500021.pdf', published_at='2026-06-25', period='2026Q1', pages=12),
    'q2': dict(url='https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0916/2026091600011.pdf', published_at='2026-09-16', period='2026Q2 and 2026H1', pages=19),
    'q3': dict(url='https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1202/2026120200003.pdf', published_at='2026-12-02', period='2026Q3', pages=12),
    'penalty': dict(url='https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0727/2026072700015.pdf', published_at='2026-07-27', period='event', pages=2),
}
NUM = r'(?:\(?-?\d[\d,]*(?:\.\d+)?\)?%?|—|–)'
RECON_COLUMNS = ['US_GAAP', 'share_based_compensation', 'leases', 'equity_securities_without_readily_determinable_fair_values', 'equity_method_investments', 'available_for_sale_debt_investments', 'convertible_senior_notes', 'software', 'business_combinations', 'IFRS']

def col(period, currency='RMB', duration='quarter'):
    return dict(period=period, currency=currency, duration=duration)

def specs(source):
    if source in ('q1', 'q3'):
        end = '2026-03-31' if source == 'q1' else '2026-09-30'
        current = '2026Q1' if source == 'q1' else '2026Q3'
        previous = '2025Q4' if source == 'q1' else '2026Q2'
        lastyear = '2025Q1' if source == 'q1' else '2025Q3'
        b = [col('2025-12-31', duration='instant'), col(end, duration='instant'), col(end,'USD','instant')]
        q = [col(lastyear), col(previous), col(current), col(current,'USD')]
        return [(8,'balance_assets',b),(9,'balance_liabilities_equity',b),(10,'income',q),(11,'per_share_and_sbc',q),(12,'non_gaap_reconciliation',q)]
    b = [col('2025-12-31',duration='instant'),col('2026-06-30',duration='instant'),col('2026-06-30','USD','instant')]
    q = [col('2025Q2'),col('2026Q1'),col('2026Q2'),col('2026Q2','USD'),col('2025H1',duration='six_months'),col('2026H1',duration='six_months'),col('2026H1','USD','six_months')]
    out = [(7,'balance_assets',b),(8,'balance_liabilities_equity',b),(9,'income',q),(10,'per_share_and_sbc',q),(11,'non_gaap_reconciliation',q),(12,'non_gaap_per_share',q)]
    for page,kind,period,duration in [(14,'usgaap_ifrs_income','2026H1','six_months'),(15,'usgaap_ifrs_income','2025H1','six_months'),(16,'usgaap_ifrs_balance','2026-06-30','instant'),(17,'usgaap_ifrs_balance','2025-12-31','instant')]:
        out.append((page,kind,[dict(col(period,duration=duration),role=role) for role in RECON_COLUMNS]))
    return out

def parse_value(raw):
    if raw in ('—','–'):
        return None  # Preserve the dash: never silently turn missing disclosure into zero.
    value = raw.replace(',','').replace('%','')
    if value.startswith('('): value = '-'+value[1:-1]
    number = float(value) if '.' in value else int(value)
    return number / 100 if raw.endswith('%') else number

def parse_page(text, n):
    pattern = re.compile(r'^(?P<label>.*?\S)\s{2,}(?P<values>'+NUM+r'(?:\s{2,}'+NUM+r'){'+str(n-1)+r'})\s*$')
    matches = [(i,pattern.match(line)) for i,line in enumerate(text.splitlines())]
    matches = [(i,m) for i,m in matches if m]
    if not matches: raise ValueError('No rows found')
    start = matches[0][0]
    lines = text.splitlines()
    rows = []
    previous = start - 1
    for i,m in matches:
        label = m['label'].strip()
        # Continuation text precedes the line containing values. Only left-hand text is eligible.
        pending = []
        if rows:
            for line in lines[previous+1:i]:
                stripped = line.strip()
                if stripped and len(line)-len(line.lstrip()) < 12 and not re.search(r'Quarter ended|Months Ended|RMB|USD|million|^\d+$', stripped):
                    pending.append(stripped)
        if label.endswith('respectively)'):
            segment = lines[previous+1:i] + [m['label']]
            first = next((j for j, line in enumerate(segment) if 'Investments (Includes' in line), None)
            if first is not None:
                pending = [line.strip() for line in segment[first:-1] if line.strip()]
        label = ' '.join(pending+[label])
        label = re.sub(r'\s+',' ',label)
        values = re.findall(NUM,m['values'])
        unit = 'million'
        if any(v.endswith('%') for v in values):unit='ratio'
        elif ('per ordinary share' in label.lower() or 'per ads' in label.lower() or 'per share' in label.lower() or label.startswith('—')) and not ('Weighted' in label):unit='per_share_or_context'
        if 'Weighted average' in label:unit='shares'
        rows.append(dict(label=label,unit=unit,raw_values=values,values=[parse_value(v) for v in values],source_line=i+1))
        previous=i
    # These schedules print two EPS pairs, then the weighted share-count pair.
    short_rows = [r for r in rows if '— Basic' in r['label'] or '— Diluted' in r['label']]
    for index, row in enumerate(short_rows if len(short_rows) == 6 else []):
        if index < 6:
            context = ['Earnings per ordinary share', 'Earnings per ADS', 'Weighted average ordinary shares outstanding'][index // 2]
            suffix = 'Basic' if index % 2 == 0 else 'Diluted'
            row['label'] = context + ' — ' + suffix
            row['unit'] = 'shares' if index >= 4 else 'per_share'
    for row in rows:
        label = row['label']
        if label == 'of long-term debt':
            row['label'] = 'Short-term debt and current portion of long-term debt'
        elif label == 'GAAP':
            row['label'] = 'Weighted average ordinary shares outstanding — Diluted-non GAAP'
            row['unit'] = 'shares'
        elif label.startswith('SHAREHOLDERS’ EQUITY '):
            row['label'] = label.replace('SHAREHOLDERS’ EQUITY ', '', 1)
        elif label.startswith('* Share-based compensation included in expenses above is as follows: '):
            row['label'] = label.split('as follows: ', 1)[1]
            row['section'] = 'share_based_compensation_in_expenses'
        if 'Non-GAAP Diluted income' in row['label']:
            row['unit'] = 'per_share'
    return rows

def build():
    tables=[]
    for source in ('q1','q2','q3'):
        text=(DEST/'raw'/f'{source}.txt').read_text()
        pages={int(n):t for n,t in re.findall(r'PAGE (\d+)\n(.*?)(?=\n\nPAGE \d+\n|\Z)',text,re.S)}
        for page,kind,columns in specs(source):
            rows=parse_page(pages[page],len(columns))
            tables.append(dict(id=f'{source}_p{page}',source=source,page=page,kind=kind,basis='US_GAAP_to_IFRS' if kind.startswith('usgaap_ifrs') else 'US_GAAP',columns=columns,rows=rows))
    manifest={k:dict(v,retrieved_at='2026-12-08',local_pdf=f'raw/{k}.pdf',local_text=f'raw/{k}.txt',sha256=hashlib.sha256((DEST/'raw'/f'{k}.pdf').read_bytes()).hexdigest()) for k,v in SOURCES.items()}
    result=dict(symbol='TCOM',hk_symbol='9961',fiscal_year=2026,as_of='2026-12-08',scope='2026报告期已发布的Q1、Q2/H1、Q3全部财务表格，含原表比较列及中期US GAAP/IFRS调节表；非2026全年年报。',money_unit='million; currency belongs to column; exceptions: shares, per-share amounts, ratios',dash_policy='原表横线保留raw_values，values=null；调节表横线按不适用/无调整理解，计算校验时才按零处理。',cash_flow_availability=dict(q1='not_disclosed_in_release',q2='not_disclosed_in_release',q3='not_disclosed_in_release',q4='not_yet_reported'),sources=manifest,tables=tables)
    (DEST/'tables.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    return result



def analyse(data):
    tables={t['id']:t for t in data['tables']}
    summary=[]
    for source, income_id, recon_id, index in [('q1','q1_p10','q1_p12',2),('q2','q2_p9','q2_p11',2),('q3','q3_p10','q3_p12',2)]:
        inc=tables[income_id]['rows']; rec=tables[recon_id]['rows']
        revenue=inc[5]['values'][index]; previous=inc[5]['values'][0]
        op=inc[10]['values'][index]; prev_op=inc[10]['values'][0]
        sbc=next(r for r in rec if r['label']=='Add: Share-based compensation')['values'][index]
        ebitda=next(r for r in rec if r['label']=='Adjusted EBITDA')['values'][index]
        prev_ebitda=next(r for r in rec if r['label']=='Adjusted EBITDA')['values'][0]
        penalty=next((r['values'][index] for r in rec if r['label'].startswith('Add: Anti-monopoly')),None)
        normalised_op=op+(penalty or 0)
        summary.append(dict(period={'q1':'2026Q1','q2':'2026Q2','q3':'2026Q3'}[source],source_table_ids=[income_id,recon_id],revenue_rmb_million=revenue,revenue_yoy=revenue/previous-1,operating_income_rmb_million=op,operating_margin=op/revenue,prior_year_operating_margin=prev_op/previous,operating_income_ex_reported_penalty=normalised_op,operating_margin_ex_reported_penalty=normalised_op/revenue,adjusted_ebitda_rmb_million=ebitda,adjusted_ebitda_yoy=ebitda/prev_ebitda-1,parent_net_income_rmb_million=inc[-1]['values'][index],non_gaap_parent_net_income_rmb_million=next(r for r in rec if r['label'].startswith('Non-GAAP net income'))['values'][index],sbc_rmb_million=sbc,sales_marketing_rmb_million=-inc[8]['values'][index],sales_marketing_yoy=inc[8]['values'][index]/inc[8]['values'][0]-1))
    return dict(quarterly_summary=summary,growth_assessment=dict(conclusion='2026年集团收入同比增速由Q1的约17%降至Q2约6%、Q3约5%；支持“今年以来集团收入增长放缓”，不代表各业务全面收缩或未来一定继续下降。',method='同季度同比，避免春节和暑期导致的环比季节性误导；同时检查费用率、扣已披露处罚的经营利润率及调整后EBITDA。',limitations=['仅三个季度，不能识别长期趋势或单独证明放缓原因。','国际平台收入、国际平台订单金额、集团收入属于不同口径；Q2披露国际平台收入增速，Q3披露订单金额增速，不能拼接为同一序列。','Q2住宿收入受contra-revenue影响，剔除这一因素需要额外调整；未以模型猜测替代公司披露。','Q2罚款影响GAAP利润，去年Q3投资处置影响净利润，二者不直接用来判断主营收入增长。']),penalty=dict(source='penalty',source_page=1,decision_received_at='2026-07-25',hk_announcement_at='2026-07-27',financial_recognition_period='2026Q2 / 2026H1',authority='国家市场监督管理总局 SAMR',disclosed_findings='公告披露涉及无正当理由限定交易及附加不合理交易条件；具体以公告及行政决定为准。',fine_rmb_million=3521,confiscated_gains_rmb_million=1658,refund_hotel_security_deposits_rmb_million=122,fine_percentage_of_2025_prc_sales=.075,fine_plus_confiscation_rmb_million=5179,reported_expense_rmb_million=5180,source_difference_rmb_million=1,difference_note='处罚公告列示3521+1658=5179；财报调节表列示5180，均为百万元。保留1百万元披露差异，不擅自解释为确定的舍入原因。退款122另列，不能再次当罚款加进5180。',treatment='金额列示一次性不代表竞争及整改影响一次性；未核实支付日期，不把确认费用等同已付现金。'),availability=data['cash_flow_availability'])


def validate(data):
    checks=[]
    def add(name,actual,expected,tolerance=0):
        checks.append(dict(check=name,actual=actual,expected=expected,tolerance=tolerance,passed=abs(actual-expected)<=tolerance))
    tables={t['id']:t for t in data['tables']}
    for t in data['tables']:
        for row in t['rows']:
            add(t['id']+': column count '+str(row['source_line']),len(row['values']),len(t['columns']))
        if t['kind']=='income':
            rows=t['rows']
            for i,column in enumerate(t['columns']):
                if column['currency']!='RMB':continue
                v=lambda n: rows[n]['values'][i] or 0
                name=t['id']+': '+column['period']
                add(name+' revenue segments',sum(v(n) for n in range(5)),v(5))
                add(name+' operating income',sum(v(n) for n in range(5,10)),v(10))
                add(name+' pretax income',sum(v(n) for n in range(10,14)),v(14))
                add(name+' net income',sum(v(n) for n in range(14,17)),v(17))
                add(name+' parent income',sum(v(n) for n in range(17,20)),v(20))
        elif t['kind']=='balance_liabilities_equity':
            source=t['source'];assets=next(a for a in data['tables'] if a['source']==source and a['kind']=='balance_assets')
            for i in (0,1):
                rows=t['rows'];get=lambda prefix: next(r['values'][i] for r in rows if r['label']==prefix)
                add(t['id']+f': balance equation {i}',get('Total liabilities')+get('MEZZANINE EQUITY')+get('Total shareholders’ equity'),assets['rows'][-1]['values'][i])
        elif t['kind'].startswith('usgaap_ifrs'):
            for row in t['rows']:
                add(t['id']+': IFRS '+row['label'],sum(v or 0 for v in row['values'][:-1]),row['values'][-1] or 0)
        elif t['kind']=='non_gaap_reconciliation':
            rows=t['rows'];start=next(i for i,r in enumerate(rows) if r['label'].startswith('Income') and 'operations' in r['label']);end=next(i for i,r in enumerate(rows) if r['label']=='Adjusted EBITDA')
            parent=next(i for i,r in enumerate(rows) if r['label'].startswith('Net income') and 'Trip.com Group' in r['label']);ng=next(i for i,r in enumerate(rows) if r['label'].startswith('Non-GAAP net income'))
            for i,column in enumerate(t['columns']):
                if column['currency']!='RMB':continue
                add(t['id']+': EBITDA '+column['period'],sum(r['values'][i] or 0 for r in rows[start:end]),rows[end]['values'][i])
                add(t['id']+': non-GAAP '+column['period'],sum(r['values'][i] or 0 for r in rows[parent:ng]),rows[ng]['values'][i])
    # Preserve all source comparative columns and verify repeated current-quarter facts across releases.
    for a,b,ia,ib in [('q1_p10','q2_p9',2,1),('q2_p9','q3_p10',2,1)]:
        for i,(ra,rb) in enumerate(zip(tables[a]['rows'],tables[b]['rows'])):
            add(f'cross-release {a}/{b} row {i}',ra['values'][ia] or 0,rb['values'][ib] or 0)
    q1=tables['q1_p10']['rows'];q2=tables['q2_p9']['rows']
    for i in range(len(q2)):
        add('H1 equals Q1+Q2 income '+str(i),(q1[i]['values'][2] or 0)+(q2[i]['values'][2] or 0),q2[i]['values'][5] or 0)
    return dict(passed=all(c['passed'] for c in checks),checks_count=len(checks),checks=checks)


def render(data,analysis,validation):
    esc=html.escape
    names={'balance_assets':'资产负债表：资产','balance_liabilities_equity':'资产负债表：负债及权益','income':'利润表','per_share_and_sbc':'每股收益、加权股数及股权激励','non_gaap_reconciliation':'GAAP与Non-GAAP调节','non_gaap_per_share':'Non-GAAP股数与每股收益','usgaap_ifrs_income':'US GAAP与IFRS利润调节','usgaap_ifrs_balance':'US GAAP与IFRS资产负债调节'}
    title='携程2026年财报表格汇总'
    parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>'+title+'</title><style>body{font:15px/1.65 system-ui;color:#18263a;margin:32px auto;max-width:1500px;padding:0 24px}h1,h2{color:#174e78}.scroll{overflow:auto;margin:18px 0 35px}table{border-collapse:collapse;min-width:850px;width:100%}th,td{border:1px solid #dce3e9;padding:9px 12px;text-align:right;white-space:nowrap}th{background:#eaf1f8}td:first-child,th:first-child{text-align:left;white-space:normal;min-width:300px}tr:nth-child(even){background:#f6f8fa}a{color:#17659b}.note{background:#fff4d8;padding:15px}pre{white-space:pre-wrap}nav a{display:inline-block;margin:5px 12px 5px 0}</style><h1>'+title+'</h1><p>截至2026-12-08；覆盖2026Q1、Q2/H1、Q3全部20张分页财务表，保留比较期、美元便利换算列、每股及股数单位、IFRS调节列。2026Q4及全年尚未披露。2026年发布的2025年年报属于上一报告年度，未混入本表。</p><p class="note">三份业绩公告未列完整现金流量表。未披露不等于零；原表横线保留为“—”，JSON中为null。金额默认百万元；每股为元/股或美元/ADS，股数为股，比例为%。括号表示负数，(0)保留原表舍入显示。中期IFRS调节为差异表，不能当作完整IFRS报表。</p><h2>季度核心指标（金额：人民币百万元）</h2>']
    cols=[('period','季度'),('revenue_rmb_million','收入'),('revenue_yoy','收入同比'),('operating_margin','GAAP经营利润率'),('operating_margin_ex_reported_penalty','仅剔除已披露处罚的经营利润率'),('adjusted_ebitda_yoy','调整后EBITDA同比'),('parent_net_income_rmb_million','归母净利润')]
    parts.append('<div class="scroll"><table><tr>'+''.join('<th>'+n+'</th>' for k,n in cols)+'</tr>')
    for row in analysis['quarterly_summary']:
        parts.append('<tr>'+''.join('<td>'+esc(f'{row[k]:.2%}' if 'yoy' in k or 'margin' in k else str(row[k]))+'</td>' for k,n in cols)+'</tr>')
    parts.append('</table></div><p>'+esc(analysis['growth_assessment']['conclusion'])+'</p><p>'+esc(analysis['growth_assessment']['method'])+'</p><h2>反垄断处罚详情</h2><p>7月25日收到决定，7月27日公告；费用在Q2/H1财报确认。处罚公告列示：罚款35.21亿元、没收违法所得16.58亿元、另退保证金1.22亿元；财报列处罚费用51.80亿元。罚款占2025年中国境内销售收入7.5%。</p><p>'+esc(analysis['penalty']['difference_note'])+'</p><p>'+esc(analysis['penalty']['treatment'])+'</p><p>监管发现及依据见<a href="raw/penalty.pdf">处罚公告原文第1页</a>。本汇总不推定未披露的付款日期或整改完成情况。</p><h2>报表目录</h2><nav>')
    parts.extend('<a href="#'+t['id']+'">'+t['source'].upper()+' P'+str(t['page'])+' '+names[t['kind']]+'</a>' for t in data['tables'])
    parts.append('</nav>')
    for t in data['tables']:
        parts.append('<h2 id="'+t['id']+'">'+t['source'].upper()+' · '+names[t['kind']]+' · 原PDF第'+str(t['page'])+'页</h2><p><a href="raw/'+t['source']+'.pdf#page='+str(t['page'])+'">本地官方PDF</a> · <a href="'+data['sources'][t['source']]['url']+'">港交所来源</a></p><div class="scroll"><table><tr><th>原始项目 / 单位</th>')
        for c in t['columns']:
            parts.append('<th>'+esc(c['period'])+'<br>'+esc(c.get('role',c['currency']))+'</th>')
        parts.append('</tr>')
        for row in t['rows']:
            parts.append('<tr><td>'+esc(row['label'])+' <small>['+esc(row['unit'])+']</small></td>'+''.join('<td>'+esc(v)+'</td>' for v in row['raw_values'])+'</tr>')
        parts.append('</table></div>')
    parts.append('<h2>检查及使用方法</h2><p>'+str(validation['checks_count'])+'项校验：'+('全部通过' if validation['passed'] else '存在差异，请检查validation.json')+'。检查涵盖分部收入、利润表逐级汇总、资产负债平衡、EBITDA与非GAAP调节、IFRS差异表横向合计、跨季重复披露及半年累计。PDF原文为最终依据，机器校验不能替代审计。</p><p>重新生成：python3 scripts/prepare_tcom_financials.py。结构化数据见tables.json；指标及处罚说明见analysis.json；完整核对见validation.json；PDF及布局文本在raw/。</p></html>')
    return ''.join(parts)


if __name__ == '__main__':
    data=build()
    analysis=analyse(data)
    validation=validate(data)
    (DEST/'analysis.json').write_text(json.dumps(analysis,ensure_ascii=False,indent=2)+'\n')
    (DEST/'validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    (DEST/'report.html').write_text(render(data,analysis,validation))
    print('Validation:',validation['passed'],validation['checks_count'])
    if not validation['passed']:
        print(json.dumps([c for c in validation['checks'] if not c['passed']],indent=2))
        raise SystemExit(1)
