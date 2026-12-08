"""Reconcile reported FCF and expose cash conversion without confusing it with FCFF."""
from .valuation import finite


def reconcile_fcf(period):
    for key in ('operating_cashflow_usd', 'asset_purchases_usd', 'asset_principal_payments_usd', 'reported_fcf_usd', 'revenue_usd', 'net_profit_usd'):
        if not finite(period.get(key)):
            raise ValueError('Missing or non-finite cash-flow fact: ' + key)
    if period['asset_purchases_usd'] < 0 or period['asset_principal_payments_usd'] < 0:
        raise ValueError('Asset cash outflows must be provided as nonnegative amounts')
    fcf = period['operating_cashflow_usd'] - period['asset_purchases_usd'] - period['asset_principal_payments_usd']
    difference = fcf - period['reported_fcf_usd']
    result = dict(label=period['label'], period_start=period['period_start'], period_end=period['period_end'],
        source=period['source'], computed_fcf_usd=fcf, reported_fcf_usd=period['reported_fcf_usd'],
        reconciliation_difference_usd=difference, reconciles=abs(difference) <= .01,
        fcf_margin=fcf / period['revenue_usd'] if period['revenue_usd'] > 0 else None,
        cfo_to_net_profit=period['operating_cashflow_usd']/period['net_profit_usd'] if period['net_profit_usd'] > 0 else None,
        fcf_to_net_profit=fcf/period['net_profit_usd'] if period['net_profit_usd'] > 0 else None)
    sbc = period.get('sbc_usd')
    if sbc is not None:
        if not finite(sbc) or sbc < 0:
            raise ValueError('Invalid stock-based compensation amount')
        result['fcf_less_sbc_expense_proxy_usd'] = fcf - sbc
        result['sbc_note'] = 'Economic-cost proxy only; SBC expense is not a current cash outflow. Do not deduct again from a GAAP-NOPAT forecast that already retains SBC.'
    strategic = ['equity_investment_purchases_usd','equity_investment_sale_proceeds_usd','acquisition_cash_paid_net_usd']
    if all(period.get(k) is not None for k in strategic):
        if not all(finite(period[k]) and period[k] >= 0 for k in strategic):
            raise ValueError('Strategic cash items must be nonnegative and finite')
        result['net_equity_investment_outflow_usd'] = period[strategic[0]] - period[strategic[1]]
        result['fcf_less_net_equity_investments_and_acquisitions_usd'] = fcf - result['net_equity_investment_outflow_usd'] - period[strategic[2]]
        result['strategic_cash_note'] = 'Selected strategic cash uses only; not company-reported FCF, complete free cash to equity, or strict FCFF.'
    return result


def cashflow_analysis(periods):
    return dict(periods=[reconcile_fcf(p) for p in periods],
        definitions=dict(reported_fcf='Operating cash flow minus disclosed asset purchases and asset principal payments; historical, financing/tax conventions are company-specific.',
                         forecast_fcff='GAAP EBIT × (1-tax) minus net reinvestment; unlevered operating cash flow used for enterprise valuation.',
                         dcf='Sum of FCFF_t/(1+r)^t plus discounted terminal value; then add net nonoperating assets and divide by a share-count assumption.'),
        interpretation=['Positive accounting profit does not guarantee cash collection; receivables, inventory, prepayments and capital expenditure can consume cash.',
                        'Do not discount reported after-interest FCF at WACC and then mechanically subtract debt; reconcile cash-flow and discount-rate definitions first.',
                        'Historical reported FCF and future model FCFF are different periods and definitions; they require a bridge, not a forced equality.'])
