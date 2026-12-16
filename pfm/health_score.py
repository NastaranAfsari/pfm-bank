# TEMPORARY STUB - person 2 replaces this file. keep the signatures.


def score(df, customer_id, user_inputs=None):
    d = df[df["customer_id"] == customer_id]
    inflow = d.loc[d["direction"] == "credit", "amount"].sum()
    outflow = d.loc[d["direction"] == "debit", "amount"].sum()
    ratio = round((inflow - outflow) / inflow, 3) if inflow else None

    needed = ["verified_monthly_income_minor", "total_emergency_fund_minor"]
    inputs = user_inputs or {}
    missing = [k for k in needed if inputs.get(k) is None]
    if missing:
        return {"status": "needs_inputs", "score": None, "missing": missing,
                "components": {"cash_surplus_ratio": ratio}}

    value = max(0, min(100, round(50 + (ratio or 0) * 100)))
    return {"status": "ok", "score": value, "missing": [],
            "components": {"cash_surplus_ratio": ratio}}
