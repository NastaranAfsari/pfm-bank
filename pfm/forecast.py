# TEMPORARY STUB - person 2 replaces this file. keep the signatures.
import pandas as pd


def forecast_cashflow(df, customer_id, months_ahead=3):
    d = df[df["customer_id"] == customer_id].copy()
    d["month"] = pd.to_datetime(d["date"]).dt.to_period("M")
    monthly = d.pivot_table(index="month", columns="direction", values="amount",
                            aggfunc="sum", fill_value=0)
    income = monthly.get("credit", pd.Series(0, index=monthly.index)).tail(3).mean()
    expense = monthly.get("debit", pd.Series(0, index=monthly.index)).tail(3).mean()

    last = monthly.index.max()
    rows = []
    for i in range(1, months_ahead + 1):
        rows.append({
            "month": str(last + i),
            "income_pred": int(income),
            "expense_pred": int(expense),
            "lower": None,
            "upper": None,
            "method": "last_3_month_average",
        })
    return pd.DataFrame(rows)
