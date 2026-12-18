"""Transparent, limited-data financial health indicator (not credit scoring).

A numeric 0..100 score requires customer-confirmed monthly income AND emergency
fund; missing fields are never silently set to zero. Historical debits and
loan payments cover only observed transactions for this bank.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd

REQUIRED = ("verified_monthly_income_minor", "total_emergency_fund_minor")
WEIGHTS = {"monthly_surplus": .40, "emergency_buffer": .35, "observed_loan_burden": .25}


def score(df: pd.DataFrame, customer_id: str, user_inputs=None) -> dict:
    inputs = {} if user_inputs is None else dict(user_inputs)
    missing = [k for k in REQUIRED if inputs.get(k) is None]
    base = {"status": "needs_inputs", "score": None, "missing": missing, "components": {}, "weights": WEIGHTS,
            "disclaimer": "امتیاز آموزشی است و فقط رفتار مشاهده‌شده در این بانک را پوشش می‌دهد؛ اعتبارسنجی نیست."}
    if missing:
        return base
    try:
        income = float(inputs["verified_monthly_income_minor"])
        fund = float(inputs["total_emergency_fund_minor"])
    except (TypeError, ValueError, OverflowError):
        return {**base, "status": "invalid_inputs", "missing": list(REQUIRED)}
    if not np.isfinite(income) or not np.isfinite(fund) or income <= 0 or fund < 0:
        return {**base, "status": "invalid_inputs", "missing": []}
    if not isinstance(df, pd.DataFrame) or not {"customer_id", "date", "amount", "direction"}.issubset(df.columns):
        return {**base, "missing": ["transaction_history"]}
    d = df.loc[df.customer_id.astype(str).eq(str(customer_id))].copy()
    d["date"] = pd.to_datetime(d.date, errors="coerce")
    d["amount"] = pd.to_numeric(d.amount, errors="coerce")
    d = d.dropna(subset=["date", "amount"])
    if d.empty:
        return {**base, "missing": ["transaction_history"]}
    last_month = d.date.max().to_period("M")
    first = last_month - 11
    d = d[d.date.dt.to_period("M") >= first]
    # Explicitly include zero-payment months; the 12-month observed horizon is
    # fixed even if the category has no transactions in one of those months.
    period_count = min(12, (last_month - d.date.min().to_period("M")).n + 1)
    if period_count < 3:
        return {**base, "missing": ["at_least_3_months_of_history"]}
    expenses = d.loc[d.direction.eq("debit"), "amount"].sum()/period_count
    if "category" in d:
        loans = d.loc[d.direction.eq("debit") & d.category.eq("loan_payment"), "amount"].sum()/period_count
    else:
        loans = 0.0
    surplus_ratio = float(np.clip((income-expenses)/income, 0, 1))
    # Three months of *observed total spending* is the target emergency buffer.
    buffer = float(np.clip(fund/max(3*expenses, 1.0), 0, 1))
    # A 40% observed loan-payment-to-income ratio maps to zero debt comfort.
    debt = float(np.clip(1 - loans/(.4*income), 0, 1))
    components = {"monthly_surplus": surplus_ratio, "emergency_buffer": buffer, "observed_loan_burden": debt}
    total = int(round(100*sum(WEIGHTS[k]*components[k] for k in WEIGHTS)))
    return {"status": "ok", "score": total, "missing": [], "components": components,
            "weights": WEIGHTS, "observed_monthly_debit_minor": int(round(expenses)),
            "observed_monthly_loan_minor": int(round(loans)), "disclaimer": base["disclaimer"]}
