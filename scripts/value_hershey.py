"""Recalculate the Hershey valuation and the proposed BUILT acquisition bridge."""
import argparse
import json
from pathlib import Path

from quant.growth import estimate


def model(inputs):
    result = estimate(inputs)
    transaction = inputs["built_transaction"]
    shares = inputs["share_count_proxy"]["value"]
    proxy_ebitda = transaction["expected_2026_sales_usd"] * transaction["expected_2026_adjusted_ebitda_margin_proxy"]
    adjustments = {}
    for row in result["scenarios"]:
        deal = transaction["scenarios"][row["name"]]
        enterprise_value = proxy_ebitda * deal["ev_to_ebitda"]
        net_value = (
            enterprise_value + deal["tax_benefit_value_usd"]
            - transaction["cash_consideration_usd"] - deal["contingent_consideration_usd"]
        )
        adjustments[row["name"]] = net_value
        row["built_transaction"] = dict(
            assumptions=deal, ebitda_proxy_usd=proxy_ebitda, enterprise_value_usd=enterprise_value,
            net_equity_adjustment_usd=net_value,
        )
        row["equity_value_with_built_usd"] = row["equity_value_usd"] + net_value
        row["value_per_share_with_built_usd"] = row["equity_value_with_built_usd"] / shares

    # Keep the base deal assumptions fixed when testing the core operating DCF.
    base_adjustment = adjustments["base"]
    for row in result["dcf_sensitivity"] + result["pe_crosscheck"]["multiples"]:
        row["equity_value_with_built_usd"] = row["equity_value_usd"] + base_adjustment
        row["value_per_share_with_built_usd"] = row["equity_value_with_built_usd"] / shares
    result["reference_market_cap_usd"] = inputs["quote"]["price_usd"] * shares
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("data/companies/HSY/valuation-inputs.json"))
    args = parser.parse_args()
    result = model(json.loads(args.inputs.read_text(encoding="utf-8")))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
