"""American vanilla option pricing and expiry P&L probabilities."""
import argparse
import json
from datetime import date
from math import erfc, exp, isfinite, log, sqrt
from pathlib import Path


def american_price(spot, strike, years, rate, volatility, kind, yield_rate=0.0, steps=600):
    """CRR tree with continuous carry and early exercise at every node."""
    if (not all(map(isfinite, (spot, strike, years, rate, volatility, yield_rate)))
            or min(spot, strike, volatility) <= 0 or years < 0 or steps < 1
            or kind not in ("call", "put")):
        raise ValueError("Invalid option parameters")
    sign = 1 if kind == "call" else -1
    if years == 0:
        return max(sign * (spot - strike), 0)
    dt = years / steps
    move = volatility * sqrt(dt)
    up, down = exp(move), exp(-move)
    p = (exp((rate - yield_rate) * dt) - down) / (up - down)
    if not 0 <= p <= 1:
        raise ValueError("Invalid CRR transition probability. Increase steps or check inputs.")
    discount = exp(-rate * dt)
    values = [max(sign * (spot * exp((2*j - steps)*move) - strike), 0)
              for j in range(steps + 1)]
    for i in range(steps - 1, -1, -1):
        for j in range(i + 1):
            exercise = sign * (spot * exp((2*j - i)*move) - strike)
            values[j] = max(exercise, discount * (p * values[j+1] + (1-p) * values[j]))
    return values[0]


def expiry_probabilities(spot, strike, years, volatility, price_drift, kind, side,
                         premium, fee_per_share=0.0):
    """Strictly positive expiry P&L, assuming the position remains open until expiry."""
    if (not all(map(isfinite, (spot, strike, years, volatility, price_drift,
                              premium, fee_per_share)))
            or min(spot, strike, years, volatility) <= 0 or min(premium, fee_per_share) < 0
            or kind not in ("call", "put") or side not in ("long", "short")):
        raise ValueError("Invalid expiry probability parameters")

    def tails(level):
        if level <= 0:
            return 0.0, 1.0
        z = (log(level / spot) - (price_drift - volatility**2 / 2) * years)
        z /= volatility * sqrt(2 * years)
        return erfc(-z) / 2, erfc(z) / 2

    downside = kind == "put"
    itm = tails(strike)[0 if downside else 1]
    net_credit = premium - fee_per_share
    if side == "short" and net_credit <= 0:
        return {"break_even": None, "profit_probability": 0.0, "itm_probability": itm}
    payoff_threshold = premium + fee_per_share if side == "long" else net_credit
    break_even = strike - payoff_threshold if downside else strike + payoff_threshold
    below_for_profit = downside == (side == "long")
    return {"break_even": break_even if break_even > 0 else None,
            "profit_probability": tails(break_even)[0 if below_for_profit else 1],
            "itm_probability": itm}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--premium", type=float, help="Override settlement with fill or executable quote")
    parser.add_argument("--fee-per-contract", type=float, default=0.0)
    parser.add_argument("--side", choices=["short", "long"], default="short")
    args = parser.parse_args()
    s = json.loads(args.snapshot.read_text(encoding="utf-8"))
    years = (date.fromisoformat(s["expiry"]) - date.fromisoformat(s["as_of"])).days / 365
    premium = s["settlement"] if args.premium is None else args.premium
    base = s["spot"], s["strike"], years
    fee = args.fee_per_contract / s["multiplier"]
    pricing = american_price(*base, s["rate"], s["implied_volatility"], s["kind"],
                             s["yield_rate"])
    drifts = {"risk_neutral": s["rate"] - s["yield_rate"]}
    drifts.update(s["annual_price_drift_scenarios"])
    print(json.dumps({
        "as_of": s["as_of"], "expiry": s["expiry"], "currency": s["currency"],
        "market_source": s["source"], "premium_input": premium,
        "premium_basis": "settlement" if args.premium is None else "user input",
        "model_price_per_share": pricing, "model_price_per_contract": pricing * s["multiplier"],
        "expiry_scenarios": {
            name: {"annual_price_drift": drift, **expiry_probabilities(
                *base, s["implied_volatility"], drift, s["kind"], args.side, premium, fee)}
            for name, drift in drifts.items()}
    }, indent=2))


if __name__ == "__main__":
    main()
