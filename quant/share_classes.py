"""Separate company equity value from conditional A/H market pricing."""
from datetime import date
from .valuation import finite


def observed_ah_ratio(snapshot):
    dates = [snapshot[k] for k in ('a_date', 'h_date', 'fx_date')]
    for value in dates:
        date.fromisoformat(value)
    if len(set(dates)) != 1:
        raise ValueError('A/H quotes and observation FX must use the same date')
    a, h, fx = (snapshot[k] for k in ('a_price_cny', 'h_price_hkd', 'cny_per_hkd'))
    if not all(finite(v) and v > 0 for v in (a, h, fx)):
        raise ValueError('A/H prices and exchange rate must be positive and finite')
    ratio = h * fx / a
    return dict(as_of=dates[0], h_to_a_cny_ratio=ratio,
                h_discount_to_a=1 - ratio, a_premium_to_h=1 / ratio - 1)


def allocate_ah(equity_cny, a_shares, h_shares, cny_per_hkd, h_to_a_ratio):
    """Preserve total equity while assuming H's CNY price / A's price = ratio."""
    if not finite(equity_cny):
        raise ValueError('Equity must be finite')
    if not all(finite(v) and v > 0 for v in (a_shares, h_shares, cny_per_hkd, h_to_a_ratio)):
        raise ValueError('Share counts, exchange rate and ratio must be positive and finite')
    a_value = equity_cny / (a_shares + h_to_a_ratio * h_shares)
    h_value = a_value * h_to_a_ratio / cny_per_hkd
    a_class = a_shares * a_value
    h_class = h_shares * h_value * cny_per_hkd
    return dict(a_value_per_share_cny=a_value, h_value_per_share_hkd=h_value,
                a_class_value_cny=a_class, h_class_value_cny=h_class,
                recombined_equity_cny=a_class + h_class,
                h_to_a_cny_ratio=h_to_a_ratio)


def apply_ah_pricing(result, inputs):
    config = inputs.get('ah_pricing')
    if not config:
        return result
    observed = observed_ah_ratio(config['observation'])
    ratio = observed['h_to_a_cny_ratio']
    shares = inputs['shares']
    a, h = shares['a_ex_treasury'], shares['h_ex_treasury']
    stress_a = a + shares['options']
    stress_h = h + sum(c['potential_shares'] for c in shares['convertibles'])
    fx = inputs['fx']['cny_per_hkd']
    if abs(fx * inputs['fx']['hkd_per_cny'] - 1) > 1e-8:
        raise ValueError('Valuation FX directions must be reciprocal')
    for row in result['scenarios'] + result['base_profit_pe_sensitivity']:
        row['ah_basic'] = allocate_ah(row['equity_value_cny'], a, h, fx, ratio)
        row['ah_dilution_stress'] = allocate_ah(row['equity_value_cny'], stress_a, stress_h, fx, ratio)
    central = next(row for row in result['scenarios'] if row['name'] == 'base')
    sensitivity = []
    for discount in config['discount_sensitivity']:
        if not finite(discount) or discount >= 1:
            raise ValueError('H discount must be finite and less than 100%')
        prices = allocate_ah(central['equity_value_cny'], stress_a, stress_h, fx, 1 - discount)
        sensitivity.append(dict(h_discount_to_a=discount, **prices))
    result['ah_pricing'] = dict(observation=observed,
        valuation_fx_as_of=inputs['fx']['as_of'],
        treatment='Hold observed A/H relative price ratio constant; allocate fixed total equity across both classes. This is a market-pricing scenario, not unequal intrinsic economic rights.',
        dilution_treatment='A options added to A class; H convertibles to H class; gross potential dilution stress only.',
        discount_sensitivity=sensitivity)
    reference = config['observation']
    result['market_comparison'] = dict(price_hkd=reference['h_price_hkd'],
        as_of=reference['h_date'], label='Same-date A/H historical observation; not current tick',
        base_ah_dilution_stress_value_vs_reference=central['ah_dilution_stress']['h_value_per_share_hkd'] / reference['h_price_hkd'] - 1)
    return result
