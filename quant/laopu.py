"""Normalised earnings valuation and an equity cash yield stress test for 06181."""
import argparse
import json
from pathlib import Path


def estimate(inputs):
    conversion = inputs["shares_100m_proxy"] * inputs["cny_per_hkd_proxy"]
    price = inputs["price_hkd"]
    cash_yield = inputs["equity_cash_yield_assumption"]
    facts = inputs["facts_cny_100m"]
    ttm_profit = facts["fy25_profit"] - facts["h125_profit"] + facts["h126_profit"]
    ttm_cfo = facts["fy25_cfo"] - facts["h125_cfo"] + facts["h126_cfo"]
    anchor = inputs["revenue_anchor"]
    annualised_revenue = 2 * anchor["h226_revenue"]
    online_base = annualised_revenue * anchor["online_share_proxy"]
    store_base = annualised_revenue - online_base
    revenue_per_store = store_base / anchor["existing_stores_proxy"]
    scenarios = []
    for scenario in inputs["scenarios"]:
        existing_store_revenue = store_base * (1 + scenario["same_store_growth"])
        new_store_revenue = (scenario["new_stores"] * revenue_per_store
                             * scenario["new_store_open_fraction"]
                             * scenario["new_store_productivity"])
        online_revenue = online_base * (1 + scenario["online_growth"])
        revenue = existing_store_revenue + new_store_revenue + online_revenue
        profit = revenue * scenario["net_margin"]
        values = [profit * multiple / conversion for multiple in scenario["pe"]]
        owner_cash = profit * scenario["owner_cash_conversion"]
        scenarios.append(dict(
            assumptions=scenario, revenue_cny_100m=revenue, profit_cny_100m=profit,
            existing_store_revenue_cny_100m=existing_store_revenue,
            new_store_revenue_cny_100m=new_store_revenue,
            online_revenue_cny_100m=online_revenue,
            margin_for_36_cny_100m=36 / revenue,
            same_store_growth_for_36_cny_100m=(
                (36 / scenario["net_margin"] - new_store_revenue - online_revenue)
                / store_base - 1
            ),
            pe_values_hkd=values, pe_price_returns=[value / price - 1 for value in values],
            assumed_owner_cash_cny_100m=owner_cash,
            cash_yield_value_hkd=owner_cash / cash_yield / conversion,
        ))
    return dict(
        inputs=inputs, market_equity_cny_100m=price * conversion,
        ttm_profit_cny_100m=ttm_profit, ttm_cfo_cny_100m=ttm_cfo,
        ttm_pe=price * conversion / ttm_profit,
        h126_cfo_to_profit=facts["h126_cfo"] / facts["h126_profit"],
        owner_cash_required_cny_100m=price * conversion * cash_yield,
        h226_profit_run_rate_cny_100m=2 * inputs["h226_broker_profit_estimate_cny_100m"],
        cash_note="Owner cash is an assumed recurring after-reinvestment equity cash flow. Historical CFO is not owner cash. Cash yield assumes flat perpetual cash flow, independently of PE assumptions.",
        scenarios=scenarios,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("data/companies/06181/valuation-inputs.json"))
    args = parser.parse_args()
    print(json.dumps(estimate(json.loads(args.inputs.read_text())), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
