# coding: utf-8
"""Reproduce conditional POP MART operating valuation; no quotes are fetched."""
import copy
import html
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/companies/09992'


def scenario_value(inputs, assumptions):
    a=assumptions
    rate,g=a['discount_rate'],a['terminal_growth']
    tax,turn,roic=a['tax_rate'],a['incremental_sales_to_capital'],a['terminal_roic']
    if not rate>g>=0 or not 0<=tax<1 or turn<=0 or roic<=g:
        raise ValueError('Invalid discount, tax, terminal or capital assumptions')
    gs,ms=a['revenue_growth'],a['operating_margins_after_cash_rent']
    if not gs or len(gs)!=len(ms):raise ValueError('Forecast horizons must match')
    rev=a['annual_revenue_anchor_cny']
    if rev<=0 or inputs['share_count_proxy']<=0 or inputs['cny_per_hkd_assumption']<=0:
        raise ValueError('Revenue, shares and FX must be positive')
    curve=[]
    for t,(growth,margin) in enumerate(zip(gs,ms),1):
        if growth<=-1 or not 0<margin<=1:raise ValueError('Invalid growth or margin')
        nr=rev*(1+growth)
        nopat=nr*margin*(1-tax)
        reinvestment=max(nr-rev,0)/turn
        fcf=nopat-reinvestment
        curve.append(dict(year=t,revenue_cny=nr,operating_margin_after_cash_rent=margin,nopat_cny=nopat,reinvestment_cny=reinvestment,fcff_cny=fcf,pv_fcff_cny=fcf/(1+rate)**t))
        rev=nr
    terminal_fcff=curve[-1]['nopat_cny']*(1+g)*(1-g/roic)
    tv=terminal_fcff/(rate-g)/(1+rate)**len(curve)
    ev=sum(r['pv_fcff_cny'] for r in curve)+tv
    b=inputs['equity_bridge']
    bridge=b['cash_equivalents_cny']+b['term_deposits_cny']-b['operating_cash_reserve_cny']-b['post_june_cash_use_uncertainty_reserve_cny']-b['noncontrolling_equity_deduction_cny']
    equity=ev+bridge
    return dict(name=a['name'],assumptions=copy.deepcopy(a),projection=curve,terminal_fcff_cny=terminal_fcff,terminal_pv_cny=tv,enterprise_value_cny=ev,terminal_fraction_of_ev=tv/ev,equity_bridge_cny=bridge,equity_value_cny=equity,value_per_share_hkd=equity/inputs['share_count_proxy']/inputs['cny_per_hkd_assumption'])


def fundamental_detail(profile):
    """Keep filed facts separate from derived growth, ratios and earnings bridges."""
    prior,current=(profile['historical'][p] for p in ('2025H1','2026H1'))
    def breakdown(block,keys):
        return [dict(name=k,prior_revenue_rmb_million=block[k]['prior_revenue'],
                     current_revenue_rmb_million=block[k]['revenue'],
                     change_rmb_million=block[k]['revenue']-block[k]['prior_revenue'],
                     growth_yoy=block[k]['revenue']/block[k]['prior_revenue']-1) for k in keys]
    regions=breakdown(profile['region_2026H1'],('asia_pacific_ex_PRC','americas','europe_other'))
    channels=breakdown(profile['overseas_channels_2026H1'],('retail_stores','online','roboshops','wholesale_other'))
    overseas=profile['region_2026H1']['overseas']
    for rows in (regions,channels):
        for field,expected in [('prior_revenue_rmb_million',overseas['prior_revenue']),('current_revenue_rmb_million',overseas['revenue'])]:
            if abs(sum(row[field] for row in rows)-expected)>.001:
                raise ValueError('Overseas revenue breakdown does not reconcile')
    bridge_fields=[('gross_profit',1),('selling_expense',-1),('administrative_expense',-1),
                   ('expected_credit_loss_reversal_net',1),('other_income',1),('other_gain_loss_net',1)]
    op_bridge=[dict(metric=k,contribution_rmb_million=(current[k]-prior[k])*sign) for k,sign in bridge_fields]
    op_delta=current['operating_profit']-prior['operating_profit']
    if abs(sum(r['contribution_rmb_million'] for r in op_bridge)-op_delta)>.001:
        raise ValueError('Operating profit bridge does not reconcile')
    parent_bridge=[dict(metric='operating_profit',contribution_rmb_million=op_delta)]
    for key,sign in [('finance_income_net',1),('equity_method_profit',1),('income_tax_expense',-1),('noncontrolling_profit',-1)]:
        parent_bridge.append(dict(metric=key,contribution_rmb_million=(current[key]-prior[key])*sign))
    parent_delta=current['parent_profit']-prior['parent_profit']
    if abs(sum(r['contribution_rmb_million'] for r in parent_bridge)-parent_delta)>.001:
        raise ValueError('Parent profit bridge does not reconcile')
    metrics=[]
    for key in ('revenue','gross_profit','operating_profit','parent_profit','selling_expense','administrative_expense'):
        metrics.append(dict(metric=key,prior_rmb_million=prior[key],current_rmb_million=current[key],
                            growth_yoy=current[key]/prior[key]-1,
                            prior_to_revenue=prior[key]/prior['revenue'],current_to_revenue=current[key]/current['revenue']))
    adjusted_prior=prior['operating_profit']-prior['exchange_gain_loss']
    adjusted_current=current['operating_profit']-current['exchange_gain_loss']
    return dict(periods=['2025H1','2026H1'],money_unit='RMB million',overseas_regions=regions,
                overseas_channels=channels,earnings_metrics=metrics,operating_profit_bridge=op_bridge,
                parent_profit_bridge=parent_bridge,
                fx_comparison=dict(prior_gain_loss_rmb_million=prior['exchange_gain_loss'],
                    current_gain_loss_rmb_million=current['exchange_gain_loss'],
                    adverse_change_rmb_million=prior['exchange_gain_loss']-current['exchange_gain_loss'],
                    operating_profit_ex_fx_prior_rmb_million=adjusted_prior,
                    operating_profit_ex_fx_current_rmb_million=adjusted_current,
                    operating_profit_ex_fx_growth=adjusted_current/adjusted_prior-1,
                    note='Analytical pre-tax comparison only; not issuer-adjusted profit, a tax adjustment or a cash-flow measure.'),
                conclusions=['海外收入减少主要由线上下降驱动，门店增长抵消了部分跌幅；不能称各渠道全面收缩。',
                             '销售及管理费用增速均低于收入，费用率小幅下降；不能将利润增速较低主要归因为费用失控。',
                             '毛利率小幅下降，汇兑损益转差是上半年报表经营利润增速落后于收入的主要直接拖累。',
                             '门店扩张收入不等于同店增长；不能由收入数据单独拆出销量、定价与汇率贡献。'])


def evaluate(inputs,profile):
    scenarios=[scenario_value(inputs,a) for a in inputs['scenarios']]
    base=next(a for a in inputs['scenarios'] if a['name']=='base')
    sensitivity=[]
    for r in inputs['sensitivity']['discount_rates']:
        for g in inputs['sensitivity']['terminal_growth_rates']:
            row=scenario_value(inputs,dict(base,discount_rate=r,terminal_growth=g))
            sensitivity.append(dict(discount_rate=r,terminal_growth=g,value_per_share_hkd=row['value_per_share_hkd']))
    cash=[]
    for period in ('2025H1','2026H1'):
        p=profile['historical'][period]
        fcf=p['cfo']-p['capex_ppe']-p['capex_intangibles']-p['lease_cash_payments']
        cash.append(dict(period=period,cfo_rmb_million=p['cfo'],cfo_to_consolidated_profit=p['cfo']/p['consolidated_profit'],cfo_less_capex_and_lease_proxy_rmb_million=fcf,note='Analytical post-lease proxy; not issuer-reported FCF or strict FCFF; excludes acquisitions and financial investment.'))
    h=profile['historical']
    ttm_parent=(h['2025FY']['parent_profit']+h['2026H1']['parent_profit']-h['2025H1']['parent_profit'])*1e6
    issued=profile['share_facts']['issued_shares_2026_11_30']
    market_cap_hkd=inputs['quote']['price_hkd']*issued
    pe=[]
    for profit in inputs['pe_crosscheck']['normalised_parent_profit_cny']:
        for multiple in inputs['pe_crosscheck']['multiples']:
            pe.append(dict(parent_profit_cny=profit,pe=multiple,equity_value_cny=profit*multiple,value_per_share_hkd=profit*multiple/inputs['share_count_proxy']/inputs['cny_per_hkd_assumption']))
    return dict(symbol='09992',valuation_date=inputs['valuation_date'],scenarios=scenarios,sensitivity=sensitivity,historical_cashflow=cash,pe_crosscheck=pe,quote_reference=inputs['quote'],market_cap_hkd_using_nov_issued_shares=market_cap_hkd,market_cap_cny_at_assumed_fx=market_cap_hkd*inputs['cny_per_hkd_assumption'],ttm_parent_profit_through_2026_06_30_cny=ttm_parent,reference_pe_on_latest_available_ttm=market_cap_hkd*inputs['cny_per_hkd_assumption']/ttm_parent,normalised_pe_at_8bn_profit=market_cap_hkd*inputs['cny_per_hkd_assumption']/8e9,judgment_range_hkd=inputs['judgment_range_hkd'],fundamental_detail=fundamental_detail(profile))


def render_fundamental_detail(detail):
    labels={'asia_pacific_ex_PRC':'亚太（中国以外）','americas':'美洲','europe_other':'欧洲及其他',
            'retail_stores':'海外零售门店','online':'海外线上','roboshops':'海外机器人商店','wholesale_other':'海外批发及其他',
            'revenue':'集团收入','gross_profit':'毛利','operating_profit':'经营利润','parent_profit':'归母净利润',
            'selling_expense':'销售费用','administrative_expense':'管理费用'}
    def revenue_table(rows):
        header='<table><tr><th>地区／渠道</th><th>2025H1</th><th>2026H1</th><th>增减额</th><th>同比</th></tr>'
        return header+''.join('<tr><td>%s</td><td>%.2f</td><td>%.2f</td><td>%+.2f</td><td>%+.1f%%</td></tr>'%
            (labels[r['name']],r['prior_revenue_rmb_million']/100,r['current_revenue_rmb_million']/100,
             r['change_rmb_million']/100,r['growth_yoy']*100) for r in rows)+'</table>'
    out='<h2>补充：海外下降在哪里</h2><p>均为2026与2025上半年同比，金额单位人民币亿元。原始金额、来源及PDF页码保留在事实数据中。</p>'
    out+=revenue_table(detail['overseas_regions'])+revenue_table(detail['overseas_channels'])
    out+='<p>海外线上同比下降约44%，门店增长只抵消部分跌幅。美洲线下增长19.5%，但零售门店由41家增至86家，不能据此推断同店改善。公司称核心IP热度回归常态、线上获客与转化能力仍需建设；这属于管理层解释，未独立拆分销量、定价及汇率贡献。</p>'
    out+='<h2>补充：利润为什么慢于收入</h2><table><tr><th>指标</th><th>2025H1</th><th>2026H1</th><th>同比</th><th>2025收入占比</th><th>2026收入占比</th></tr>'
    for r in detail['earnings_metrics']:
        out+='<tr><td>%s</td><td>%.2f</td><td>%.2f</td><td>%+.1f%%</td><td>%.2f%%</td><td>%.2f%%</td></tr>'%(labels[r['metric']],r['prior_rmb_million']/100,r['current_rmb_million']/100,r['growth_yoy']*100,r['prior_to_revenue']*100,r['current_to_revenue']*100)
    out+='</table>'
    fx=detail['fx_comparison']
    out+='<p>汇兑由收益%.2f亿元变为损失%.2f亿元，税前同比拖累%.2f亿元，已经计入经营利润。仅机械剔除两期汇兑损益，经营利润从%.2f亿元增至%.2f亿元，同比增长%.1f%%。这不是官方调整纯利、税后结果或现金流指标。</p>'%(fx['prior_gain_loss_rmb_million']/100,-fx['current_gain_loss_rmb_million']/100,fx['adverse_change_rmb_million']/100,fx['operating_profit_ex_fx_prior_rmb_million']/100,fx['operating_profit_ex_fx_current_rmb_million']/100,fx['operating_profit_ex_fx_growth']*100)
    out+='<p>销售与管理费用增速均低于收入、费用率小幅下降，因此不把利润增速偏低主要归因为费用失控。毛利率下降由公司归因为高毛利海外业务占比下降及原材料采购成本上升。汇兑波动与海外需求压力应分开看；不能因剔除汇兑后利润增长较快就忽略Q3收入下滑。</p>'
    return out


def render(inputs,profile,result):
    esc=html.escape
    rows=''.join('<tr><td>%s</td><td>%.0f</td><td>%.1f</td><td>%.1f%%</td></tr>'%(r['name'],r['equity_value_cny']/1e8,r['value_per_share_hkd'],r['terminal_fraction_of_ev']*100) for r in result['scenarios'])
    intro='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>泡泡玛特基本面与条件估值</title><style>body{font:16px/1.75 system-ui;max-width:1050px;margin:35px auto;padding:24px;color:#16263c}table{border-collapse:collapse;width:100%}th,td{border:1px solid #dde4eb;padding:12px;text-align:right}td:first-child,th:first-child{text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f7fa;padding:16px}</style><h1>泡泡玛特 09992：基本面与条件估值</h1><p>研究日2026-12-08。完整财务截至2026-06-30；最新经营更新为10月27日Q3收入区间；行情参考12月7日已完成收盘134港元，非实时价。</p><p>判断：IP运营能力有价值，但海外收入、现金转化和库存周转已承压。2025爆款峰值盈利不可直接资本化。核心审慎区间80–110港元，DCF基准约88港元；这不是所有情景区间或统计置信区间。</p><h2>关键事实</h2><p>H1收入171.73亿元（+23.8%），归母50.38亿元（+10.1%）；中国收入+47.3%，海外-11.1%。Q3集团同比-45%至-50%、美洲-70%至-75%，尚无Q3利润表。THE MONSTERS H1收入44.54亿元（同比-7.5%）占26%；星星人26.50亿元（+580.6%），表明多IP扩张能力，但不能证明已抵消后续全球退潮。</p><p>库存61.02亿元，周转201天（对比2025全年123天，有季节性和期间差异）。H1经营现金流36.37亿元，去年59.77亿元；现金缴税由11.90亿元增至32.20亿元，是主要影响因素。扣购建资产和租赁付款后的现金流代理24.10亿元，去年53.39亿元。该代理不是官方FCF或严格FCFF，不能简单乘二预测全年。</p><h2>估值情景</h2><table><tr><th>情景</th><th>股权价值/亿元人民币</th><th>港元/股</th><th>终值占经营价值</th></tr>'''
    text=intro+rows+'</table><p>'+esc(inputs['method'])+'</p><p>'+esc(inputs['forecast_anchor_note'])+'</p><p>基准正常年度收入320亿元、未来增长0%/8%/8%/6%/4%，扣现金租金后的经营利润率33%到34%，税率25%，折现11.5%，永续增长2.5%，终值ROIC20%。维护性资本开支假设抵消非租赁折旧摊销；增长另扣再投资。净非经营资产约79.35亿元，使用六月余额并扣分析预留，非实时净现金。估值股数13.34亿股，汇率0.856人民币/港元均为分析代理。</p><p>PE检查以70–80亿元正常归母利润、16–18倍分析倍数得到约98–126港元，PE不再次加现金。市场按最新已披露TTM盈利约11.5倍，看起来低，但该盈利仍包含2025H2峰值；按80亿元正常盈利约19.1倍。DCF与PE分歧保留，不机械取平均。</p><h2>跟踪重点</h2><p>海外同店与销量、新IP复购、线上收入、库存天数和减值、税款正常化后的现金转化。Q3库存及利润尚未披露，不推测为事实；二手价格变化也不能直接替代公司收入。</p><h2>来源</h2><ul>'
    text=text.replace('<h2>关键事实</h2>', '<p><a href="financials/index.html">查看上市以来全部财报、历年主报表摘要及原始PDF</a></p><h2>关键事实</h2>')
    text=text.replace('<h2>来源</h2>',render_fundamental_detail(result['fundamental_detail'])+'<h2>来源</h2>')
    for src in profile['sources'].values():text+='<li><a href="'+esc(src['url'],quote=True)+'">'+esc(src['title'])+'</a></li>'
    text+='</ul>'
    for title,obj in [('财务事实',profile),('全部估值假设',inputs),('计算与敏感度',result)]:text+='<h2>'+title+'</h2><pre>'+esc(json.dumps(obj,ensure_ascii=False,indent=2))+'</pre>'
    return text+'</html>'


def main():
    inputs=json.loads((DATA/'valuation-inputs.json').read_text())
    profile=json.loads((DATA/'profile.json').read_text())
    result=evaluate(inputs,profile)
    (DATA/'valuation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    (DATA/'report.html').write_text(render(inputs,profile,result))
    for row in result['scenarios']:
        print(row['name'],round(row['equity_value_cny']/1e8,1),'RMB 100m;',round(row['value_per_share_hkd'],2),'HKD/share')
    print('PE latest-available TTM:',round(result['reference_pe_on_latest_available_ttm'],2))

if __name__=='__main__':main()
