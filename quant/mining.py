"""Explicit normalised earnings scenarios; not a mine-by-mine NAV."""
import argparse
import copy
import html
import json
from pathlib import Path
from .valuation import finite
from .share_classes import apply_ah_pricing


def map_benchmark_prices(inputs):
    """Explicit proxy mapping, preserving relative product pricing differentials."""
    inputs = copy.deepcopy(inputs)
    mapping = inputs.get('benchmark_mapping')
    if not mapping:
        return inputs
    for commodity, benchmark in mapping.items():
        products = [p for p in inputs['products'] if p['commodity'] == commodity]
        if not products or not all(finite(p['quantity']) and p['quantity'] > 0 and
                                   finite(p['unit_price_cny']) and p['unit_price_cny'] > 0 for p in products):
            raise ValueError('Invalid benchmark product reference')
        if any(p['quantity_unit'] != benchmark['unit'] for p in products):
            raise ValueError('Benchmark and product units must match')
        reference = sum(p['quantity'] * p['unit_price_cny'] for p in products) / sum(p['quantity'] for p in products)
        target = benchmark['price_cny_per_unit']
        if not finite(target) or target <= 0:
            raise ValueError('Invalid benchmark price')
        benchmark['historical_weighted_realized_price_cny'] = reference
        for scenario in inputs['scenarios']:
            multiplier = scenario['benchmark_multipliers'][commodity]
            if not finite(multiplier) or multiplier <= 0:
                raise ValueError('Invalid benchmark scenario multiplier')
            scenario[commodity + '_realized_price_change'] = target * multiplier / reference - 1
    return inputs


def estimate(inputs):
    inputs = map_benchmark_prices(inputs)
    financial = inputs['financial_anchor']
    scale = 12 / financial['months']
    if financial['months'] not in (3, 6, 9, 12):
        raise ValueError('Unsupported financial period')
    anchor = financial['recurring_parent_profit_cny'] * scale
    conversion = financial['parent_profit_cny'] / financial['profit_before_tax_cny']
    shares = inputs['shares']
    basic = shares['a_ex_treasury'] + shares['h_ex_treasury']
    # Gross potential dilution stress, not IFRS diluted EPS / treasury-stock method.
    stress = basic + shares['options'] + sum(c['potential_shares'] for c in shares['convertibles'])
    fx = inputs['fx']['hkd_per_cny']
    if not all(finite(x) and x > 0 for x in (anchor, basic, stress, fx, conversion)):
        raise ValueError('Invalid financial anchors, shares or exchange rate')
    debt = inputs['debt_snapshot']
    debt_proxy = sum(debt['components_cny'].values())
    net_debt_proxy = debt_proxy - debt['cash_equivalents_cny']
    output = dict(method='normalised_parent_earnings_times_assumed_PE',
                  research_date=inputs['research_date'], currency='CNY',
                  anchor_annualised_recurring_profit_cny=anchor,
                  assumed_incremental_parent_profit_conversion=conversion,
                  basic_shares=basic, gross_potential_dilution_stress_shares=stress,
                  net_debt_proxy_cny=net_debt_proxy,
                  net_debt_date=debt['as_of'], benchmark_mapping=inputs.get('benchmark_mapping'), scenarios=[])
    for scenario in inputs['scenarios']:
        gross_delta = 0
        for product in inputs['products']:
            change = scenario[product['commodity'] + '_realized_price_change']
            volume = scenario['sales_volume_change']
            cost = scenario['unit_cost_change']
            pe = scenario['pe']
            if not all(finite(x) for x in (change, volume, cost, pe)) or min(change, volume, cost) <= -1 or pe <= 0:
                raise ValueError('Invalid scenario')
            q, p, c = (product[k] for k in ('quantity', 'unit_price_cny', 'unit_cost_cny'))
            if not all(finite(x) and x > 0 for x in (q,p,c)):
                raise ValueError('Invalid product data')
            gross_delta += (q * (1 + volume) * (p * (1 + change) - c * (1 + cost)) - q * (p - c)) * scale
        earnings = anchor + gross_delta * conversion
        equity = earnings * pe
        output['scenarios'].append(dict(name=scenario['name'], assumptions=scenario,
            normalised_parent_profit_cny=earnings, equity_value_cny=equity,
            gross_profit_delta_cny=gross_delta,
            basic_value_per_share_hkd=equity / basic * fx,
            dilution_stress_value_per_share_hkd=equity / stress * fx))
    central = next(r for r in output['scenarios'] if r['name'] == 'base')
    output['base_profit_pe_sensitivity'] = [dict(pe=pe,
        equity_value_cny=central['normalised_parent_profit_cny'] * pe,
        dilution_stress_value_per_share_hkd=central['normalised_parent_profit_cny'] * pe / stress * fx)
        for pe in inputs['base_pe_sensitivity']]
    output['market_comparison'] = dict(
        price_hkd=inputs['quote']['price_hkd'], as_of=inputs['quote']['as_of'],
        label='Reference historical quote; not current tick',
        base_dilution_stress_value_vs_reference=central['dilution_stress_value_per_share_hkd'] / inputs['quote']['price_hkd'] - 1)
    output['limitations'] = inputs['limitations']
    return apply_ah_pricing(output, inputs)


def report(result, inputs):
    def yi(n):
        return f'{n / 1e8:,.0f}'
    central = next(r for r in result['scenarios'] if r['name'] == 'base')
    sensitivity = result['base_profit_pe_sensitivity']
    def h_price(row):
        return row['ah_dilution_stress']['h_value_per_share_hkd'] if 'ah_dilution_stress' in row else row['dilution_stress_value_per_share_hkd']
    rows = ''.join('<tr><td>' + r['name'] + '</td><td>' + yi(r['normalised_parent_profit_cny']) + '</td><td>' + str(r['assumptions']['pe']) + '</td><td>' + yi(r['equity_value_cny']) + '</td><td>' + f"{h_price(r):.2f}" + '</td></tr>' for r in result['scenarios'])
    links = ''.join('<li><a href="' + html.escape(s['url'], quote=True) + '">' + html.escape(s['title']) + '</a></li>' for s in inputs['sources'])
    notes = ''.join('<li>' + html.escape(s) + '</li>' for s in result['limitations'])
    overview = f"基准约{yi(central['equity_value_cny'])}亿元；同一基准盈利配{min(r['pe'] for r in sensitivity)}–{max(r['pe'] for r in sensitivity)}倍PE约{yi(min(r['equity_value_cny'] for r in sensitivity))}–{yi(max(r['equity_value_cny'] for r in sensitivity))}亿元。"
    ah_text = ''
    ah_table = ''
    if 'ah_pricing' in result:
        observed = result['ah_pricing']['observation']
        ah_text = f"A/H市场定价：以{observed['as_of']}同日观察值为参照，H股相对A股折价{observed['h_discount_to_a']:.2%}（A股相对H股溢价{observed['a_premium_to_h']:.2%}）。保持此价比时，基准H股压力值{h_price(central):.2f}港元。股权总值不变。"
        ah_table = '<h2>A/H折价敏感度（基准盈利、12倍PE、潜在摊薄压力）</h2><table><tr><th>H股相对A股折价</th><th>A股参考/人民币</th><th>H股参考/港元</th></tr>' + ''.join(f"<tr><td>{r['h_discount_to_a']:.2%}</td><td>{r['a_value_per_share_cny']:.2f}</td><td>{r['h_value_per_share_hkd']:.2f}</td></tr>" for r in result['ah_pricing']['discount_sensitivity']) + '</table>'
        ah_text += ' 以下每股列已包含A/H相对定价假设；不是不考虑价差的经济权利均分值。'
    revision = inputs.get('revision_note', '')
    assumptions = json.dumps(central['assumptions'],ensure_ascii=False)
    metadata = f"研究日：{inputs['research_date']}；财务截止：{inputs['financial_anchor']['period_end']}；股本：{inputs['shares']['as_of']}；报价仅为{inputs['quote']['as_of']}历史参考。"
    return '''<!doctype html><html lang="zh"><meta charset="utf-8"><title>紫金矿业估值研究</title>
<style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto;padding:0 24px;color:#18253b}table{border-collapse:collapse;width:100%}td,th{border:1px solid #dce2eb;padding:12px;text-align:right}td:first-child,th:first-child{text-align:left}h1{color:#123f70}pre{white-space:pre-wrap;background:#f3f6fa;padding:18px;font-size:12px}</style>
<h1>紫金矿业：正常化盈利情景估值</h1><p>''' + html.escape(metadata) + '</p><p>' + html.escape(overview) + '</p><p>' + html.escape(ah_text) + '</p><p>' + html.escape(revision) + '''</p>
<p>人民币整体普通股股权价值，不是企业价值或H股单一类别市值。这是条件估值，不是统计置信区间；完整分矿山NAV尚未建立。</p>
<table><tr><th>情景</th><th>归母盈利/亿元</th><th>假设PE</th><th>股权价值/亿元</th><th>H股摊薄压力参考/港元每股</th></tr>''' + rows + '</table>' + ah_table + '<p>基准假设：</p><pre>' + html.escape(assumptions) + '</pre><h2>边界与风险</h2><ul>' + notes + '</ul><h2>资料来源</h2><ul>' + links + '</ul><h2>完整输入与假设</h2><pre>' + html.escape(json.dumps(map_benchmark_prices(inputs),ensure_ascii=False,indent=2)) + '</pre></html>'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs', default='data/companies/02899/valuation-inputs.json')
    p.add_argument('--output', default='output/02899-valuation')
    args = p.parse_args()
    inputs = json.loads(Path(args.inputs).read_text())
    result = estimate(inputs)
    directory = Path(args.output)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / 'valuation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    (directory / 'report.html').write_text(report(result, inputs))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
