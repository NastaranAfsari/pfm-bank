# TEMPORARY STUB - person 2 replaces this file. keep the signatures.
import pandas as pd

from pfm.categories import label


def _mine(df, customer_id):
    d = df[df["customer_id"] == customer_id].copy()
    d["month"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m")
    return d


def monthly_summary(df, customer_id):
    d = _mine(df, customer_id)
    out = d.groupby(["month", "direction", "category"], as_index=False)["amount"].sum()
    return out.rename(columns={"amount": "total"})


def insights(df, customer_id):
    d = _mine(df, customer_id)
    if d.empty:
        return []
    last = d["month"].max()
    m = d[d["month"] == last]
    inflow = m.loc[m["direction"] == "credit", "amount"].sum()
    outflow = m.loc[m["direction"] == "debit", "amount"].sum()
    msgs = [f"در ماه {last} جریان نقد خالص شما {(inflow - outflow) / 100:,.2f} کرون بوده است."]
    debits = m[m["direction"] == "debit"]
    if not debits.empty:
        top = debits.groupby("category")["amount"].sum().idxmax()
        msgs.append(f"بیشترین برداشت این ماه مربوط به «{label(top)}» است.")
    return msgs
