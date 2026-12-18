"""Unusual amount screening with history available *before* each transaction.

This is not fraud detection. Returns a numeric robust Z-score or None if the
comparison history is insufficient/constant, plus an explanation in Persian.
"""
from __future__ import annotations
import numpy as np
import pandas as pd


def detect(df: pd.DataFrame, customer_id: str) -> pd.DataFrame:
    cols = ["transaction_id", "score", "reason", "flag", "status"]
    if not isinstance(df, pd.DataFrame) or not {"customer_id", "transaction_id", "date", "amount", "direction", "category"}.issubset(df.columns):
        raise ValueError("detect needs customer_id, transaction_id, date, amount, direction, category")
    d = df.loc[df.customer_id.astype(str).eq(str(customer_id))].copy()
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["date"] = pd.to_datetime(d.date, errors="coerce")
    d["amount"] = pd.to_numeric(d.amount, errors="coerce")
    d = d.dropna(subset=["date", "amount", "transaction_id"])
    d = d.loc[d.amount.ge(0)].sort_values(["date", "transaction_id"]).copy()
    rows = []
    # Work with one customer only; observations from the same calendar day are
    # never used as 'past' (their intraday ordering is unknown in Berka).
    for day, today in d.groupby(d.date.dt.normalize(), sort=True):
        past = d[d.date.dt.normalize() < day]
        for _, txn in today.iterrows():
            baseline = past[past.direction.eq(txn.direction) & past.category.eq(txn.category)]
            baseline_kind = "تراکنش‌های هم‌دسته"
            if len(baseline) < 8:
                baseline = past[past.direction.eq(txn.direction)]
                baseline_kind = "واریزهای" if txn.direction == "credit" else "برداشت‌های"
            if len(baseline) < 5:
                rows.append({"transaction_id": txn.transaction_id, "score": None,
                             "reason": "تاریخچه کافی پیش از این تراکنش وجود ندارد.",
                             "flag": False, "status": "insufficient_history"})
                continue
            logs = np.log1p(baseline.amount.to_numpy(dtype=float))
            med = float(np.median(logs))
            mad = float(np.median(np.abs(logs-med)))
            if mad < 1e-12:
                rows.append({"transaction_id": txn.transaction_id, "score": None,
                             "reason": "پراکندگی مبنا صفر است و نمی‌توان امتیاز مطمئن محاسبه کرد.",
                             "flag": False, "status": "zero_MAD"})
                continue
            z = float(0.67448975*(np.log1p(float(txn.amount))-med)/mad)
            flag = bool(abs(z)>3.5)
            reason = (f"مبلغ نسبت به {baseline_kind} قبلی این مشتری غیرعادی است و باید بررسی شود."
                      if flag else "مبلغ نسبت به سوابق پیشین این مشتری در محدوده معمول است.")
            rows.append({"transaction_id": txn.transaction_id, "score": z,
                         "reason": reason, "flag": flag, "status": "needs_review" if flag else "scored"})
    return pd.DataFrame(rows, columns=cols)
