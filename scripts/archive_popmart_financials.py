# coding: utf-8
"""Archive POP MART filings and extract traceable tables without guessing column semantics.
Run with the bundled Python runtime (pypdfium2 required for PDF extraction).
Default: offline rebuild from checked-in PDFs. --download: restore missing source PDFs.
"""
import argparse
import concurrent.futures
import hashlib
import html
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'data/companies/09992/financials'
NUMBER=r'(?:\([+\-−]?\d[\d,]*(?:\.\d+)?\)%?|[+\-−]?\d[\d,]*(?:\.\d+)?%?|[—–−-])'
TAIL=re.compile(r'(?P<values>'+NUMBER+r'(?:\s+'+NUMBER+r'){1,})\s*$')


def write_export(path,text):
    path.write_text("\n".join(line.rstrip() for line in text.splitlines()).rstrip()+"\n")


def parse_number(raw):
    if raw in ('—','–','−','-'):return None
    s=raw.replace(',','').replace('−','-').replace('%','')
    if s.startswith('('):s='-'+s[1:-1]
    value=float(s) if '.' in s else int(s)
    return value/100 if raw.endswith('%') else value


def numeric_rows(text):
    rows=[];lines=text.splitlines()
    for i,line in enumerate(lines):
        match=TAIL.search(line)
        if not match:continue
        prefix=line[:match.start()].strip()
        # A row can be a wrapped numeric-only continuation. Keep it and its context.
        tokens=re.findall(NUMBER,match['values'])
        if not prefix and len(tokens)==2 and all(re.fullmatch(r'20\d\d',t) for t in tokens):continue
        rows.append(dict(line=i+1,label_raw=prefix,numeric_tokens_raw=tokens,
                         numeric_values=[parse_number(t) for t in tokens],
                         raw_line=line,preceding_context=lines[max(0,i-3):i],
                         status='raw_extraction_column_semantics_not_inferred'))
    return rows


def section(text,kind):
    if kind=='quarterly_update':return 'business_update'
    head=re.sub(r'\s+',' ',text).upper()
    if 'CONTENTS' in head and 'CORPORATE INFORMATION' in head:return 'contents'
    if 'FINANCIAL SUMMARY' in head:return 'financial_summary'
    if 'MANAGEMENT DISCUSSION' in head:return 'management_discussion'
    if re.search(r'NOTES? TO (?:THE )?(?:INTERIM )?(?:CONDENSED )?CONSOLIDATED',head):return 'financial_notes'
    if 'STATEMENT' in head and 'CASH FLOW' in head:return 'cash_flow'
    if 'CONSOLIDATED BALANCE' in head:return 'balance_sheet'
    if 'STATEMENT' in head and 'CHANGES IN EQUITY' in head:return 'changes_equity'
    if 'STATEMENT' in head and ('PROFIT OR LOSS' in head or 'COMPREHENSIVE INCOME' in head):return 'profit_loss'
    if 'FINANCIAL SUMMARY' in head or 'RESULTS HIGHLIGHTS' in head:return 'financial_summary'
    if 'MANAGEMENT DISCUSSION' in head:return 'management_discussion'
    return 'other'


def restore_document(document):
    path=DEST/document['local_pdf']
    if path.exists():return
    request=Request(document['url'],headers={'User-Agent':'Financial research archive contact local user'})
    with urlopen(request,timeout=90) as response:payload=response.read()
    if not payload.startswith(b'%PDF'):raise ValueError('Source did not return PDF: '+document['id'])
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(payload)


def extract_document(document):
    import pypdfium2 as pdfium
    path=DEST/document['local_pdf']
    payload=path.read_bytes();digest=hashlib.sha256(payload).hexdigest()
    if document.get('sha256') and document['sha256']!=digest:
        raise ValueError('Source digest changed: '+document['id'])
    outdir=DEST/'extracted';outdir.mkdir(exist_ok=True)
    outfile=outdir/(document['id']+'.json')
    if outfile.exists():
        saved=json.loads(outfile.read_text())
        if saved.get('source_sha256')==digest and saved.get('schema_version')==2:
            return dict(document,sha256=digest,bytes=len(payload),pages=saved['page_count'],table_pages=sum(bool(p['rows']) for p in saved['pages']),numeric_rows=sum(len(p['rows']) for p in saved['pages']),extracted_file=str(outfile.relative_to(DEST)))
    pages=[]
    with pdfium.PdfDocument(str(path)) as pdf:
        for i in range(len(pdf)):
            page=pdf[i]
            tp=page.get_textpage()
            text=tp.get_text_bounded().replace('\r\n','\n').replace('\r','\n')
            tp.close();page.close()
            pages.append(dict(pdf_page=i+1,section=section(text,document['kind']),text=text,rows=numeric_rows(text)))
    saved=dict(schema_version=2,document_id=document['id'],source_url=document['url'],source_sha256=digest,
               report_year=document['report_year'],report_period=document['period'],published_at=document['published_at'],
               page_count=len(pages),extraction_engine='pypdfium2.get_text_bounded',
               unit_policy='Original table headings are authoritative. Numeric tokens may include note references, years, ratios, shares, USD/HKD and RMB amounts. Never treat the raw numeric array as a uniform money series.',
               dash_policy='Raw dash preserved; numeric null does not automatically mean zero.',pages=pages)
    outfile.write_text(json.dumps(saved,ensure_ascii=False,indent=2)+'\n')
    write_export(outdir/(document['id']+'.txt'),'\n\n'.join('PDF PAGE '+str(p['pdf_page'])+'\n'+p['text'] for p in pages)+'\n')
    return dict(document,sha256=digest,bytes=len(payload),pages=len(pages),table_pages=sum(bool(p['rows']) for p in pages),numeric_rows=sum(len(p['rows']) for p in pages),extracted_file=str(outfile.relative_to(DEST)))


STYLE='''body{font:15px/1.7 system-ui;color:#183048;max-width:1350px;margin:30px auto;padding:0 22px}h1,h2,h3{color:#174d74}table{border-collapse:collapse;width:100%}td,th{padding:9px 12px;border:1px solid #d9e2ea;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#eaf1f8}a{color:#17649a}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f7fa;padding:16px}details{margin:15px 0;border:1px solid #dde5ed;padding:12px}summary{cursor:pointer;font-weight:600}.scroll{overflow:auto}.note{background:#fff4d8;padding:15px}small{color:#536b80}input{font:inherit;padding:8px;width:70%}'''


def render_document(document):
    data=json.loads((DEST/document['extracted_file']).read_text());esc=html.escape
    out=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>'+esc(document['title'])+'</title><style>'+STYLE+'</style><h1>'+esc(document['title'])+'</h1><p><a href="../index.html">返回历年目录</a> · <a href="../'+document['local_pdf']+'">完整原始PDF</a> · <a href="'+document['url']+'">港交所来源</a></p><p class="note">本页逐页保留原表表头、上下文及数值行。数字列为原始提取，可能含附注编号、比较期、股数、百分比和不同币种，不自动假定每列单位。复杂跨行表格以原PDF为准。搜索可定位IP、地区、库存、现金流等项目。</p><label>筛选页面 <input id="query" placeholder="例如：THE MONSTERS、Inventories、Cash flows"></label>']
    for page in data['pages']:
        # Keep every page, including tables not detected by the numeric-row rule.
        out.append('<details class="page"><summary>PDF第'+str(page['pdf_page'])+'页 · '+page['section']+' · '+str(len(page['rows']))+'个数值行</summary><p><a href="../'+document['local_pdf']+'#page='+str(page['pdf_page'])+'">查看原PDF该页</a></p><pre>'+esc(page['text'])+'</pre>')
        if page['rows']:
            out.append('<div class="scroll"><table><tr><th>原始行标签（空白表示跨行，见上方原文）</th><th>原表数值序列（不推断统一口径）</th></tr>')
            for row in page['rows']:out.append('<tr><td>'+esc(row['label_raw'])+'</td><td>'+esc(' | '.join(row['numeric_tokens_raw']))+'</td></tr>')
            out.append('</table></div>')
        out.append('</details>')
    out.append('''<script>document.getElementById('query').addEventListener('input',e=>{const q=e.target.value.toLowerCase();document.querySelectorAll('.page').forEach(p=>{p.hidden=!!q&&!p.textContent.toLowerCase().includes(q);if(q&&!p.hidden)p.open=true;else if(!q)p.open=false;});});</script></html>''')
    folder=DEST/'reports';folder.mkdir(exist_ok=True);write_export(folder/(document['id']+'.html'),''.join(out))


def coverage(manifest):
    docs=manifest['documents'];rows=[]
    for year in range(2020,2027):
        found=[d for d in docs if d['report_year']==year]
        rows.append(dict(year=year,annual_report=any(d['kind']=='annual_report' for d in found),interim_report=any(d['kind']=='interim_report' for d in found),q1_update=any(d['kind']=='quarterly_update' and d['period']=='Q1' for d in found),q3_update=any(d['kind']=='quarterly_update' and d['period']=='Q3' for d in found)))
    return dict(listing_date=manifest['listing_date'],as_of=manifest['as_of'],years=rows,
                notes=['2020年报覆盖全年，其中大部分期间在上市之前；比较列中的2019及更早数据不作为上市后独立报告。',
                       '2020H1、Q1、Q3早于上市日，不属于上市后独立定期披露。',
                       '2021Q1未在指定港交所公告目录检索到独立业务更新；这不是零收入，也未由H1反推。',
                       '2026全年与2026Q4尚未发布；Q1/Q3更新不等同完整财务报表。',
                       '港澳台曾归海外、后纳入中国口径，历年地区分类须读原表，不能直接拼接。',
                       '所有数值行均保留表头与页码，但原始提取不等于每张附注表已完成统一字段映射和逐项审计。'])


def normalise_main_statements(manifest):
    """Map only two-period primary statements; retain notes/equity tables as raw data."""
    periods=[]
    patterns={
        'revenue':('profit_loss',r'^Revenue\b'),
        'gross_profit':('profit_loss',r'^Gross profit\b'),
        'operating_profit':('profit_loss',r'^Operating profit\b'),
        'parent_profit':('profit_loss',r'Owners of the Company'),
        'consolidated_profit':('profit_loss',r'^Profit for the (?:year|period)\b(?! attributable)'),
        'total_assets':('balance_sheet',r'^Total assets\b'),
        'total_liabilities':('balance_sheet',r'^Total liabilities\b(?!\s+and)'),
        'total_equity':('balance_sheet',r'^Total equity\b(?!\s+and)'),
        'inventory':('balance_sheet',r'^Inventories\b'),
        'cash_equivalents':('balance_sheet',r'^Cash and cash equivalents\b'),
        'operating_cashflow':('cash_flow',r'Net cash (?:generated from|provided by|from) operating activities'),
        'capex_ppe':('cash_flow',r'^Purchases? of property, plant and equipment'),
        'capex_intangibles':('cash_flow',r'^Purchases? of intangible assets'),
        'lease_payments':('cash_flow',r'^Payment(?:s)? of lease liabilities'),
    }
    for doc in manifest['documents']:
        if doc['kind'] not in ('annual_report','interim_report'):continue
        source=json.loads((DEST/doc['extracted_file']).read_text())
        # The actual primary income page has both Revenue and Cost of sales.
        starts=[p['pdf_page'] for p in source['pages'] if p['section']=='profit_loss'
                and any(re.match(r'^Revenue\b',r['label_raw'],re.I) for r in p['rows'])
                and any(re.match(r'^Cost of sales\b',r['label_raw'],re.I) for r in p['rows'])]
        if not starts:raise ValueError('Missing main income statement: '+doc['id'])
        first=max(starts)
        core=[p for p in source['pages'] if p['pdf_page']>=first and p['section'] in ('profit_loss','balance_sheet','cash_flow','changes_equity')]
        facts={};statements=[]
        for page in core:
            if page['section']=='changes_equity':continue # Multiple movements/periods; do not force into 2 columns.
            mapped=[]
            for row in page['rows']:
                label=row['label_raw'];tokens=row['numeric_tokens_raw']
                if re.search(r'ANNUAL REPORT|INTERIM REPORT|POP MART',row['raw_line'],re.I):continue
                if len(tokens)<2 or all(re.fullmatch(r'20\d\d',v) for v in tokens[-2:]):continue
                context=re.sub(r'\s+',' ',' '.join(row['preceding_context']+[row['raw_line']]))
                label_context=label
                if not label or label.lower() in ('activities','equivalents') or not re.search(r'[A-Za-z]',label):label_context=context
                current,prior=row['numeric_values'][-2:]
                units='RMB per share' if re.search(r'per share|Basic|Diluted',label,re.I) else 'RMB thousand; confirm original heading for any exception'
                mapped.append(dict(label_raw=label,label_context=label_context,current_raw=tokens[-2],comparative_raw=tokens[-1],current_value=current,comparative_value=prior,unit=units,pdf_page=page['pdf_page'],source_line=row['line']))
                for key,(kind,pattern) in patterns.items():
                    if key in facts or page['section']!=kind:continue
                    if re.search(pattern,label_context,re.I):
                        facts[key]=dict(current_cny=None if current is None else current*1000,
                                        comparative_cny=None if prior is None else prior*1000,
                                        current_raw=tokens[-2],comparative_raw=tokens[-1],source_pdf_page=page['pdf_page'],source_line=row['line'],unit_in_source='RMB thousand')
            statements.append(dict(kind=page['section'],pdf_page=page['pdf_page'],rows=mapped))
        periods.append(dict(document_id=doc['id'],year=doc['report_year'],period=doc['period'],source_url=doc['url'],main_statement_start_pdf_page=first,
                            current_flow_period=f"{doc['report_year']}-01-01/{doc['report_year']}-"+('12-31' if doc['period']=='FY' else '06-30'),
                            comparative_flow_period=f"{doc['report_year']-1}-01-01/{doc['report_year']-1}-"+('12-31' if doc['period']=='FY' else '06-30'),
                            current_balance_date=str(doc['report_year'])+('-12-31' if doc['period']=='FY' else '-06-30'),comparative_balance_date=str(doc['report_year']-1)+'-12-31',
                            facts=facts,statements=statements))
    result=dict(symbol='09992',money_unit='CNY for facts; source units retained per row',periods=periods,
                note='FY and H1 are separate series. No Q2/H2/Q4 flow, EPS or cash flow is inferred. Comparative values are the values printed in each report, not an automatic restatement overlay. Equity movement and complex note tables remain fully available in the raw archive.')
    (DEST/'main-statements.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    return result


def validate_statements(main):
    checks=[];differences=[]
    by_period={(p['year'],p['period']):p for p in main['periods']}
    required=('revenue','gross_profit','operating_profit','consolidated_profit','parent_profit','total_assets','total_equity','total_liabilities','inventory','cash_equivalents','operating_cashflow','capex_ppe','capex_intangibles','lease_payments')
    flows=('revenue','gross_profit','operating_profit','consolidated_profit','parent_profit','operating_cashflow','capex_ppe','capex_intangibles','lease_payments')
    for period in main['periods']:
        facts=period['facts'];name=period['document_id']
        checks.append(dict(check=name+': required fields',passed=set(required)<=facts.keys()))
        for column in ('current_cny','comparative_cny'):
            amounts=[facts[k][column] for k in ('total_assets','total_liabilities','total_equity')]
            ok=all(v is not None for v in amounts) and abs(amounts[0]-amounts[1]-amounts[2])<10
            checks.append(dict(check=name+': balance equation '+column,passed=ok))
        for metric in required:
            previous=by_period.get((period['year']-1,period['period'] if metric in flows else 'FY'))
            if not previous:continue
            now=facts[metric]['comparative_cny'];then=previous['facts'][metric]['current_cny']
            equal=(now is None and then is None) or (now is not None and then is not None and abs(now-then)<10)
            item=dict(check=name+': comparative '+metric,passed=equal,comparative_cny=now,previous_report_current_cny=then)
            # A printed comparative may legitimately be restated. Preserve the difference for review.
            if not equal:differences.append(item)
            else:checks.append(item)
    return dict(checks=checks,passed=all(c['passed'] for c in checks),comparative_differences=differences,
                note='Comparative differences are retained for review, not silently overwritten. These checks do not audit every note table or certify column extraction.')


def render_index(manifest,cover):
    esc=html.escape
    out=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>泡泡玛特上市以来财报档案</title><style>'+STYLE+'</style><h1>泡泡玛特上市以来财报档案</h1><p>上市日：2020-12-11；收集截止：'+manifest['as_of']+'。完整年报与半年报、对应业绩公告、季度业务更新分别保留，重复披露不相加。</p><p class="note">原始PDF为最终依据。年度、半年度、单季度和同比区间不能混用；金额单位、币种、股数及百分比以各原表表头为准。下方完整报告覆盖主报表、地区/渠道/IP收入、库存和现金流等附注，并保留所有其他原始页面。</p><h2>覆盖情况</h2><table><tr><th>报告年度</th><th>完整年报</th><th>完整中报</th><th>Q1更新</th><th>Q3更新</th></tr>']
    for r in cover['years']:
        vals=[]
        for k in ['annual_report','interim_report','q1_update','q3_update']:
            if r[k]:v='已收集'
            elif r['year']==2020 and k!='annual_report':v='早于上市'
            elif r['year']==2026 and k=='annual_report':v='尚未发布'
            else:v='未检索到独立披露'
            vals.append(v)
        out.append('<tr><td>'+str(r['year'])+'</td>'+''.join('<td>'+v+'</td>' for v in vals)+'</tr>')
    out.append('</table><h2>历年主报表摘要</h2><p>金额为人民币亿元；FY与H1分别列示。资本开支和租赁支付保留原表现金流负号。比较期及其单位、源文件页码保存在<a href="main-statements.json">主报表结构化数据</a>中。</p>')
    main=json.loads((DEST/'main-statements.json').read_text())
    labels=[('revenue','收入'),('parent_profit','归母净利润'),('operating_cashflow','经营现金流'),('inventory','期末库存'),('cash_equivalents','期末现金等价物')]
    for kind in ('FY','H1'):
        out.append('<h3>'+('年度' if kind=='FY' else '半年度')+'</h3><div class="scroll"><table><tr><th>期间</th>'+''.join('<th>'+label+'</th>' for key,label in labels)+'</tr>')
        for p in main['periods']:
            if p['period']!=kind:continue
            out.append('<tr><td>'+str(p['year'])+kind+'</td>'+''.join('<td>'+('未披露' if p['facts'].get(key,{}).get('current_cny') is None else f"{p['facts'][key]['current_cny']/1e8:.2f}")+'</td>' for key,label in labels)+'</tr>')
        out.append('</table></div>')
    out.append('<h2>全部文件</h2><table><tr><th>年度／期间及类型</th><th>原始PDF</th><th>表格与全文</th><th>发布日期</th><th>页数</th><th>数值行</th></tr>')
    for d in manifest['documents']:
        out.append('<tr><td>'+esc(d['id'])+'</td><td><a href="'+d['local_pdf']+'">下载PDF</a></td><td><a href="reports/'+d['id']+'.html">浏览表格</a> / <a href="'+d['extracted_file']+'">JSON</a></td><td>'+d['published_at']+'</td><td>'+str(d['pages'])+'</td><td>'+str(d['numeric_rows'])+'</td></tr>')
    out.append('</table><h2>口径及使用限制</h2><ul>'+''.join('<li>'+esc(n)+'</li>' for n in cover['notes'])+'</ul><p><a href="manifest.json">文件来源与SHA-256清单</a> · <a href="coverage.json">覆盖情况JSON</a> · <a href="validation.json">档案完整性检查</a> · <a href="../report.html">返回基本面估值报告</a></p></html>')
    write_export(DEST/'index.html',''.join(out))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--download',action='store_true');args=parser.parse_args()
    manifest=json.loads((DEST/'manifest.json').read_text())
    if args.download:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(restore_document,manifest['documents']))
    documents=[]
    # PDFium is not thread safe. Separate processes isolate its native document handles.
    with concurrent.futures.ProcessPoolExecutor(max_workers=4) as pool:
        for d in pool.map(extract_document,manifest['documents']):
            documents.append(d);print(d['id'],d['pages'],'pages',d['numeric_rows'],'rows',flush=True)
    manifest['documents']=documents
    (DEST/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    cover=coverage(manifest);(DEST/'coverage.json').write_text(json.dumps(cover,ensure_ascii=False,indent=2)+'\n')
    main_statements=normalise_main_statements(manifest)
    for d in documents:render_document(d)
    checks=[]
    for d in documents:
        saved=json.loads((DEST/d['extracted_file']).read_text())
        checks.append(dict(document_id=d['id'],pdf_digest_matches=hashlib.sha256((DEST/d['local_pdf']).read_bytes()).hexdigest()==d['sha256'],all_pdf_pages_retained=len(saved['pages'])==d['pages'],page_numbers_contiguous=[p['pdf_page'] for p in saved['pages']]==list(range(1,d['pages']+1)),has_searchable_text=sum(len(p['text']) for p in saved['pages'])>100,all_rows_have_context=all('preceding_context' in r for p in saved['pages'] for r in p['rows'])))
    financial_checks=validate_statements(main_statements)
    validation=dict(status='archive_integrity_and_main_statement_checks_not_financial_audit',documents_count=len(documents),pages_count=sum(d['pages'] for d in documents),numeric_rows_count=sum(d['numeric_rows'] for d in documents),checks=checks,main_statement_checks=financial_checks,passed=all(all(v for k,v in c.items() if k!='document_id') for c in checks) and financial_checks['passed'])
    (DEST/'validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    render_index(manifest,cover)
    print(json.dumps({k:v for k,v in validation.items() if k not in ('checks','main_statement_checks')},indent=2))
    print('Main statement checks:',len(financial_checks['checks']),'comparative differences:',len(financial_checks['comparative_differences']))
    if not validation['passed']:raise SystemExit(1)

if __name__=='__main__':main()
