"""USD operating DCF for growth companies, with explicit reinvestment and SBC treatment."""
import argparse
import copy
import html
import json
from pathlib import Path
from .valuation import finite
from .cashflow import cashflow_analysis


def revenue_anchor(inputs):
    """Use a full-year anchor for seasonal businesses; otherwise normalise fiscal weeks."""
    anchor = inputs["anchor"]
    if "annual_revenue_usd" in anchor:
        value = anchor["annual_revenue_usd"]
        if not finite(value) or value <= 0:
            raise ValueError("Invalid annual revenue anchor")
        return value
    value = anchor["quarter_revenue_guide_usd"]
    if not finite(value) or value <= 0 or anchor["quarter_weeks"] not in (13, 14):
        raise ValueError("Invalid quarterly revenue guide or fiscal week count")
    return value / anchor["quarter_weeks"] * 52


def scenario_value(inputs, scenario):
    anchor = inputs['anchor']
    revenue = revenue_anchor(inputs)
    growths, margins = scenario['revenue_growth'], scenario['gaap_operating_margins']
    rate, terminal_growth = scenario['discount_rate'], scenario['terminal_growth']
    tax, turnover, roic = scenario['tax_rate'], scenario['incremental_sales_to_capital'], scenario['terminal_roic']
    shares = inputs['share_count_proxy']['value']
    values = [rate, terminal_growth, tax, turnover, roic, shares]
    if not all(finite(v) for v in values) or not rate > terminal_growth >= 0 or not 0 <= tax < 1 or turnover <= 0 or shares <= 0 or roic <= terminal_growth:
        raise ValueError('Invalid discount rate, terminal assumptions, tax, capital ratio or shares')
    if not growths or len(growths) != len(margins):
        raise ValueError('Growth and margin horizons must match')
    curve = []
    for year, (growth, margin) in enumerate(zip(growths, margins), 1):
        if not finite(growth) or not finite(margin) or growth < 0 or not 0 < margin <= 1:
            raise ValueError('Require nonnegative growth and positive margins no greater than 100%')
        next_revenue = revenue * (1 + growth)
        nopat = next_revenue * margin * (1 - tax)
        reinvestment = (next_revenue - revenue) / turnover
        fcff = nopat - reinvestment
        curve.append(dict(year=year, revenue_usd=next_revenue, gaap_operating_margin=margin,
            nopat_usd=nopat, net_reinvestment_usd=reinvestment, fcff_usd=fcff,
            pv_fcff_usd=fcff / (1 + rate) ** year))
        revenue = next_revenue
    terminal_nopat = curve[-1]['nopat_usd'] * (1 + terminal_growth)
    terminal_fcff = terminal_nopat * (1 - terminal_growth / roic)
    terminal_pv = terminal_fcff / (rate - terminal_growth) / (1 + rate) ** len(curve)
    enterprise = sum(r['pv_fcff_usd'] for r in curve) + terminal_pv
    b = inputs['equity_bridge']
    bridge = (b['cash_usd'] + b['marketable_debt_securities_usd'] - b['operating_cash_reserve_usd']
        + b['marketable_equity_usd'] * (1 - b['marketable_equity_haircut'])
        + b['nonmarketable_securities_usd'] * (1 - b['nonmarketable_haircut']) - b['debt_usd'] - b.get('other_equity_claims_usd', 0))
    equity = enterprise + bridge
    return dict(name=scenario['name'], assumptions=copy.deepcopy(scenario), projection=curve,
        enterprise_value_usd=enterprise, equity_bridge_usd=bridge,
        equity_value_usd=equity, value_per_share_usd=equity / shares,
        terminal_pv_usd=terminal_pv, terminal_fraction_of_ev=terminal_pv / enterprise)


def estimate(inputs):
    if inputs['currency'] != 'USD':
        raise ValueError('This model requires USD inputs')
    anchor = inputs['anchor']
    revenue_anchor(inputs)
    if not finite(inputs['equity_bridge'].get('other_equity_claims_usd', 0)) or inputs['equity_bridge'].get('other_equity_claims_usd', 0) < 0:
        raise ValueError('Invalid other equity claims')
    bridge = inputs['equity_bridge']
    for field in ('cash_usd','marketable_debt_securities_usd','operating_cash_reserve_usd','marketable_equity_usd','nonmarketable_securities_usd','debt_usd'):
        if not finite(bridge[field]) or bridge[field] < 0:
            raise ValueError('Invalid equity bridge amount')
    if any(not finite(bridge[k]) or not 0 <= bridge[k] <= 1 for k in ('marketable_equity_haircut','nonmarketable_haircut')):
        raise ValueError('Investment haircut must be between 0 and 100%')
    rows = [scenario_value(inputs,s) for s in inputs['scenarios']]
    base_assumptions = next(s for s in inputs['scenarios'] if s['name'] == 'base')
    base = next(s for s in rows if s['name'] == 'base')
    sensitivity = []
    for rate in inputs['sensitivity']['discount_rates']:
        for growth in inputs['sensitivity']['terminal_growth_rates']:
            assumptions = dict(base_assumptions, discount_rate=rate, terminal_growth=growth)
            result = scenario_value(inputs,assumptions)
            sensitivity.append(dict(discount_rate=rate, terminal_growth=growth,
                value_per_share_usd=result['value_per_share_usd'], equity_value_usd=result['equity_value_usd']))
    # Approximate operating-to-net earnings, excluding investment revaluation gains.
    normalised_net = base['projection'][0]['nopat_usd'] - inputs['pe_crosscheck']['net_interest_expense_pretax_usd'] * (1-base_assumptions['tax_rate'])
    eps = normalised_net / inputs['share_count_proxy']['value']
    multiples = [dict(pe=pe, value_per_share_usd=eps * pe,
        equity_value_usd=normalised_net * pe) for pe in inputs['pe_crosscheck']['multiples']]
    return dict(symbol=inputs['symbol'], research_date=inputs['research_date'], currency='USD',
        financial_status=inputs['financial_status'],
        normalised_52_week_revenue_runrate_usd=revenue_anchor(inputs),
        scenarios=rows, dcf_sensitivity=sensitivity,
        cashflow_quality=cashflow_analysis(inputs.get('historical_cashflows', [])),
        operating_notes=inputs.get('operating_notes', {}),
        pe_crosscheck=dict(normalised_forward_net_profit_proxy_usd=normalised_net, eps_proxy_usd=eps, multiples=multiples,
            note='Analyst-assumed PE, not peer-verified; investment gains excluded. No second net-debt deduction or asset bridge addition.'),
        reference_quote=inputs['quote'], share_count_proxy=inputs['share_count_proxy'], limitations=inputs['limitations'])


def report(result, inputs):
    esc = html.escape
    rows = ''.join(f"<tr><td>{esc(r['name'])}</td><td>{r['equity_value_usd']/1e12:.2f}</td><td>{r['value_per_share_usd']:.1f}</td><td>{r['terminal_fraction_of_ev']:.1%}</td></tr>" for r in result['scenarios'])
    sens = ''.join(f"<tr><td>{r['discount_rate']:.1%}</td><td>{r['terminal_growth']:.1%}</td><td>{r['value_per_share_usd']:.1f}</td></tr>" for r in result['dcf_sensitivity'])
    historical = inputs.get('historical_cashflows', [])
    reconciled = result['cashflow_quality']['periods']
    cash_rows = ''.join(f"<tr><td>{esc(p['label'])}</td><td>{p['operating_cashflow_usd']/1e8:.2f}</td><td>{p['asset_purchases_usd']/1e8:.2f}</td><td>{p['asset_principal_payments_usd']/1e8:.2f}</td><td>{r['computed_fcf_usd']/1e8:.2f}</td><td>{'通过' if r['reconciles'] else '不一致'}</td></tr>" for p,r in zip(historical,reconciled))
    cash_section = '<h2>历史自由现金流核对（亿美元）</h2><p>公司FCF = 经营现金流 − 购建资产现金 − 相关资产本金支付。</p><table><tr><th>期间</th><th>经营现金流</th><th>购建资产</th><th>资产本金</th><th>计算FCF</th><th>与披露核对</th></tr>' + cash_rows + '</table><p>本表是历史公司FCF；估值预测采用未扣融资利息的FCFF，二者不能直接等同。详细现金转化率、股权激励和战略投资支出分析见下方计算结果。</p>'
    explanation = '<h2>现金流折现是什么</h2><p>未来的钱折算成今天的钱：现值 = 未来现金流 ÷ (1 + 折现率)^年数。例如一年后100美元，折现率10%，今天值90.91美元；两年后100美元今天值82.64美元。这是纯示例，不是NVDA现金流预测。企业价值是预测现金流与终值的折现合计，调整净非经营资产后才得到股权价值。</p>'
    margin_notes = inputs.get('operating_notes', {}).get('gross_margin', {})
    explanation += '<h2>毛利率指引下降的依据</h2><p>' + esc(margin_notes.get('summary', '未录入解释')) + '</p><p>毛利率=(收入−销售成本)/收入；经营利润率还需扣研发、销售和管理等经营费用。模型使用GAAP经营利润率，并非直接把毛利率当作净现金利润率。</p>'
    notes = ''.join('<li>'+esc(n)+'</li>' for n in inputs['limitations'])
    sources = ''.join('<li><a href="'+esc(s['url'],quote=True)+'">'+esc(s['title'])+'</a></li>' for s in inputs['sources'].values())
    return '''<!doctype html><html lang="zh"><meta charset="utf-8"><title>NVDA条件估值</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto;padding:0 24px;color:#18253b}table{border-collapse:collapse;width:100%}th,td{padding:12px;border:1px solid #dde3ec;text-align:right}th:first-child,td:first-child{text-align:left}pre{white-space:pre-wrap;background:#f4f6fa;padding:18px;font-size:12px}</style><h1>英伟达 NVDA：USD条件估值</h1>''' + '<p>研究日：'+esc(inputs['research_date'])+'；最新完整美股收盘参考：'+esc(inputs['quote']['as_of'])+'。</p><p>'+esc(inputs['financial_status'])+'</p><p>DCF为主，盈利倍数为交叉检查。使用未来滚动年度、年末折现；不是精确按财政年度末日期折现的目标价。</p><table><tr><th>情景</th><th>普通股权益/万亿美元</th><th>美元/股</th><th>终值占企业价值</th></tr>'+rows+'</table><h2>基准业务假设下的折现率/长期增长敏感度</h2><table><tr><th>折现率</th><th>长期增长</th><th>美元/股</th></tr>'+sens+'</table>'+cash_section+explanation+'<h2>局限与风险</h2><ul>'+notes+'</ul><h2>资料来源</h2><ul>'+sources+'</ul><h2>计算结果</h2><pre>'+esc(json.dumps(result,ensure_ascii=False,indent=2))+'</pre><h2>全部事实与假设</h2><pre>'+esc(json.dumps(inputs,ensure_ascii=False,indent=2))+'</pre></html>'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs',default='data/companies/NVDA/valuation-inputs.json')
    p.add_argument('--output',default='output/NVDA-valuation')
    args=p.parse_args()
    try:
        inputs=json.loads(Path(args.inputs).read_text())
        result=estimate(inputs)
        directory=Path(args.output)
        directory.mkdir(parents=True,exist_ok=True)
        (directory/'valuation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        (directory/'report.html').write_text(report(result,inputs))
        print(json.dumps({r['name']:dict(equity_trillion_usd=r['equity_value_usd']/1e12,usd_per_share=r['value_per_share_usd']) for r in result['scenarios']},indent=2))
    except (ValueError,KeyError,OSError) as e:
        p.exit(2,'Error: '+str(e)+'\n')

if __name__=='__main__':
    main()
