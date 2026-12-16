# TEMPORARY STUB - person 2 replaces this file. keep the signatures.
import numpy as np
import pandas as pd


def detect(df, customer_id):
    d = df[(df["customer_id"] == customer_id) & (df["direction"] == "debit")]
    v = np.log1p(d["amount"].astype(float))
    med = v.median()
    mad = (v - med).abs().median()
    if not mad:
        return pd.DataFrame(columns=["transaction_id", "score", "reason", "status"])
    z = 0.6745 * (v - med) / mad
    flagged = d[z.abs() > 3.5]
    return pd.DataFrame({
        "transaction_id": flagged["transaction_id"],
        "score": z[z.abs() > 3.5].round(2),
        "reason": "مبلغ با الگوی قبلی حساب فاصله زیادی دارد",
        "status": "needs_review",
    }).reset_index(drop=True)
