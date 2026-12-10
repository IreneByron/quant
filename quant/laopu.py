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
        store_count = anchor["existing_stores_proxy"]
        units = scenario.get("annual_jewelry_units_per_existing_store")
        unit_price = scenario.get("jewelry_net_revenue_per_unit_cny")
        jewelry_share = scenario.get("jewelry_share_of_store_revenue")
        regional_results = {}
        if "regions" in scenario:
            counts = anchor["existing_stores_by_region_proxy"]
            if counts.keys() != scenario["regions"].keys() or sum(counts.values()) != store_count:
                raise ValueError("Regional starting stores must reconcile to the total")
            new_store_factor = scenario["new_store_open_fraction"] * scenario["new_store_productivity"]
            for region, assumptions in scenario["regions"].items():
                count = counts[region]
                new = assumptions["new_stores"]
                regional_units = assumptions["annual_jewelry_units"]
                regional_price = assumptions["jewelry_net_revenue_per_unit_cny"]
                if count <= 0 or new < 0 or regional_units <= 0 or regional_price <= 0 or not 0 < jewelry_share <= 1:
                    raise ValueError("Invalid regional unit economics")
                per_store = regional_units * regional_price / jewelry_share / 1e8
                regional_results[region] = dict(
                    existing_stores=count, new_stores=new, year_end_stores=count + new,
                    jewelry_units_per_store=regional_units,
                    jewelry_units_per_calendar_day=regional_units / 365,
                    jewelry_net_revenue_per_unit_cny=regional_price,
                    revenue_per_store_cny_100m=per_store,
                    allocated_profit_per_store_cny_100m=per_store * scenario["net_margin"],
                    existing_revenue_cny_100m=count * per_store,
                    new_revenue_cny_100m=new * per_store * new_store_factor,
                )
            new_count = sum(row["new_stores"] for row in regional_results.values())
            if new_count != scenario["new_stores"]:
                raise ValueError("Regional new stores must reconcile to the total")
            existing_per_store = sum(row["existing_revenue_cny_100m"] for row in regional_results.values()) / store_count
            new_per_store = sum(row["new_revenue_cny_100m"] for row in regional_results.values()) / new_count if new_count else 0
        elif any(value is not None for value in (units, unit_price, jewelry_share)):
            if not (units and units > 0 and unit_price and unit_price > 0
                    and jewelry_share and 0 < jewelry_share <= 1):
                raise ValueError("Require positive units, net unit price and jewelry revenue share")
            existing_per_store = units * unit_price / jewelry_share / 1e8
            new_store_factor = scenario["new_store_open_fraction"] * scenario["new_store_productivity"]
            new_per_store = existing_per_store * new_store_factor
        else:
            # Preserve the original results when loading a revenue-growth scenario.
            existing_per_store = revenue_per_store * (1 + scenario["same_store_growth"])
            new_per_store = (revenue_per_store * scenario["new_store_open_fraction"]
                             * scenario["new_store_productivity"])
        existing_store_revenue = store_count * existing_per_store
        new_store_revenue = scenario["new_stores"] * new_per_store
        offline_revenue = existing_store_revenue + new_store_revenue
        online_revenue = online_base * (1 + scenario["online_growth"])
        revenue = offline_revenue + online_revenue
        profit = revenue * scenario["net_margin"]
        values = [profit * multiple / conversion for multiple in scenario["pe"]]
        owner_cash = profit * scenario["owner_cash_conversion"]
        scenarios.append(dict(
            assumptions=scenario, revenue_cny_100m=revenue, profit_cny_100m=profit,
            regional_stores=regional_results,
            existing_store_revenue_cny_100m=existing_store_revenue,
            new_store_revenue_cny_100m=new_store_revenue,
            online_revenue_cny_100m=online_revenue,
            offline_revenue_cny_100m=offline_revenue,
            offline_revenue_share=offline_revenue / revenue,
            online_revenue_share=online_revenue / revenue,
            existing_store_unit_economics=dict(
                jewelry_units=units,
                jewelry_units_per_calendar_day=units / 365 if units is not None else None,
                jewelry_net_revenue_per_unit_cny=unit_price,
                revenue_cny_100m=existing_per_store,
                allocated_profit_cny_100m=existing_per_store * scenario["net_margin"],
            ),
            new_store_first_year_unit_economics=dict(
                jewelry_units=units * new_store_factor if units is not None else None,
                jewelry_net_revenue_per_unit_cny=unit_price,
                revenue_cny_100m=new_per_store,
                allocated_profit_cny_100m=new_per_store * scenario["net_margin"],
            ),
            equity_values_cny_100m=[profit * multiple for multiple in scenario["pe"]],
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
