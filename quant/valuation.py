"""Traceable company facts and explicit-assumption FCFF scenarios. No live quotes."""
import argparse
import json
import math
from pathlib import Path


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def diagnose(profile):
    facts = profile['financials']
    def get(metric, end):
        matches = [f for f in facts if f['metric'] == metric and f['period_end'] == end]
        if len(matches) != 1:
            raise ValueError('Ambiguous or missing fact: ' + metric + ' ' + end)
        fact = matches[0]
        if not finite(fact['value']) or fact['source'] not in profile['sources']:
            raise ValueError('Invalid or unsourced financial fact')
        return fact['value']
    periods = sorted({f['period_end'] for f in facts if f['metric'] == 'revenue'})
    if len(periods) < 2:
        raise ValueError('Need two comparable revenue periods')
    now, prior = periods[-1], periods[-2]
    # Never compare a half-year flow against nine months or a full year.
    revenue_facts = [f for f in facts if f['metric'] == 'revenue' and f['period_end'] in (now, prior)]
    from datetime import date
    spans = [(date.fromisoformat(f['period_end']).month,
              date.fromisoformat(f['period_end']).day,
              date.fromisoformat(f['period_start']).month,
              date.fromisoformat(f['period_start']).day) for f in revenue_facts]
    if len(set(spans)) != 1:
        raise ValueError('Revenue periods must have matching month/day boundaries')
    revenue, previous = get('revenue', now), get('revenue', prior)
    if revenue <= 0 or previous <= 0:
        raise ValueError('Revenue must be positive')
    result = {
        'symbol': profile['symbol'], 'period_end': now,
        'comparison_period_end': prior,
        'revenue_growth_yoy': revenue / previous - 1,
        'valuation_status': 'incomplete_inputs_no_fair_value_claim',
        'missing_inputs': profile['gaps']
    }
    available = {f['metric'] for f in facts if f['period_end'] == now}
    if 'gross_profit' in available:
        result['gross_margin'] = get('gross_profit', now) / revenue
        result['prior_gross_margin'] = get('gross_profit', prior) / previous
    elif 'cost_of_revenue' in available:
        result['gross_margin'] = 1 - get('cost_of_revenue', now) / revenue
        result['prior_gross_margin'] = 1 - get('cost_of_revenue', prior) / previous
    if 'rd_expense' in available:
        result['rd_to_revenue'] = get('rd_expense', now) / revenue
    if 'parent_net_profit' in available:
        result['parent_profit_growth_yoy'] = get('parent_net_profit', now) / get('parent_net_profit', prior) - 1
        result['parent_net_margin'] = get('parent_net_profit', now) / revenue
    if {'operating_cashflow', 'net_profit', 'capex_cash_paid'} <= available:
        result['operating_cashflow_to_consolidated_profit'] = get('operating_cashflow', now) / get('net_profit', now)
        result['operating_cashflow_less_capex_proxy_cny'] = get('operating_cashflow', now) - get('capex_cash_paid', now)
        result['cashflow_proxy_note'] = 'Consolidated operating cash flow less long-term asset purchases; not parent FCFE or strict FCFF, excludes acquisitions and other investments.'
    return result


def dcf(assumptions):
    """Explicit annual FCFF in CNY; net bridge must be supplied for same date."""
    required = ('valuation_date', 'cashflow_currency', 'fcff', 'discount_rate',
                'terminal_growth', 'net_equity_bridge_cny', 'rationale')
    if any(k not in assumptions for k in required):
        raise ValueError('Missing scenario fields: ' + ', '.join(required))
    if assumptions['cashflow_currency'] != 'CNY' or not assumptions['rationale']:
        raise ValueError('Require CNY cash flows and documented rationale')
    from datetime import date
    date.fromisoformat(assumptions['valuation_date'])
    flows = assumptions['fcff']
    rate, growth = assumptions['discount_rate'], assumptions['terminal_growth']
    bridge = assumptions['net_equity_bridge_cny']
    if not flows or not all(finite(v) for v in flows) or not all(finite(v) for v in (rate,growth,bridge)):
        raise ValueError('Cash flows, rates and bridge must be finite')
    if not rate > growth > -1 or rate <= 0 or flows[-1] <= 0:
        raise ValueError('Require positive discount rate > terminal growth > -1 and positive terminal FCFF')
    explicit = sum(f / (1 + rate) ** t for t,f in enumerate(flows, 1))
    terminal = flows[-1] * (1 + growth) / (rate - growth) / (1 + rate) ** len(flows)
    equity = explicit + terminal + bridge
    result = dict(valuation_date=assumptions['valuation_date'], currency='CNY',
                  enterprise_value=explicit + terminal, terminal_value_pv=terminal,
                  equity_value=equity, assumptions=assumptions,
                  warning='User-supplied scenario, not a calibrated fair value estimate; FCFF must include future losses and reinvestment. Bridge must reconcile cash, debt, leases, minorities and other claims. Financing dilution requires separate treatment.')
    shares, fx = assumptions.get('diluted_shares'), assumptions.get('hkd_per_cny')
    if shares is not None or fx is not None:
        if not finite(shares) or not finite(fx) or shares <= 0 or fx <= 0:
            raise ValueError('Provide both positive diluted shares and HKD per CNY')
        result['scenario_value_per_share_hkd'] = equity * fx / shares
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile', default='data/companies/02513/profile.json')
    p.add_argument('--scenario', help='Optional explicit FCFF assumptions JSON')
    p.add_argument('--output', help='Defaults to output/<profile directory>-analysis.json')
    args = p.parse_args()
    try:
        result = diagnose(json.loads(Path(args.profile).read_text()))
        if args.scenario:
            result['scenario'] = dcf(json.loads(Path(args.scenario).read_text()))
        path = Path(args.output or ('output/' + Path(args.profile).parent.name + '-analysis.json'))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as e:
        p.exit(2, 'Error: ' + str(e) + '\n')

if __name__ == '__main__':
    main()
