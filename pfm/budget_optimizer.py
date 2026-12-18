"""Goal-driven, constrained monthly spending budget (minor 0.01 CZK).

The optimizer preserves *identified* regular bank commitments and suggests
maximum category envelopes. Unknown bank-purpose codes are not re-labelled as
shopping, food, rent, etc. Bank inflows are never silently called salary.
"""
from __future__ import annotations

import math
import numpy as np
import pandas as pd
from scipy.optimize import linprog

MANDATORY = ("household_payment", "loan_payment", "insurance_payment")


def _minor(value, label: str, positive: bool = False) -> int:
    try:
        f = float(value)
    except (ValueError, TypeError, OverflowError) as e:
        raise ValueError(f"{label} must be a non-negative number") from e
    if not np.isfinite(f) or f < 0 or (positive and f <= 0) or not f.is_integer():
        raise ValueError(f"{label} must be a non-negative integer number of minor CZK units")
    return int(f)


def _month_medians(d: pd.DataFrame, categories: list[str], periods: pd.PeriodIndex) -> dict[str, int]:
    payments = d[d.direction.eq("debit") & d.category.isin(categories)]
    if payments.empty:
        return {}
    grouped = payments.groupby([payments.date.dt.to_period("M"), "category"]).amount.sum()
    result = {}
    for cat in categories:
        if cat not in grouped.index.get_level_values(1):
            continue
        # For known recurring obligations, median among months when paid is a
        # conservative floor, but it does not guarantee all obligations are known.
        paid = grouped.xs(cat, level=1)
        result[cat] = int(round(float(paid.median())))
    return result


def recommend_budget(df: pd.DataFrame, customer_id: str, goal_amount, goal_months,
                     monthly_income=None) -> dict:
    missing = {"status": "needs_user_goal", "feasible": None, "budget": {},
               "monthly_saving": None, "known_commitments": {}, "income_basis": None,
               "reason": "مبلغ هدف و تعداد ماه‌های رسیدن به هدف را وارد کنید."}
    if goal_amount is None or goal_months is None:
        return missing
    try:
        goal = _minor(goal_amount, "goal_amount")
        months = _minor(goal_months, "goal_months", positive=True)
        if monthly_income is not None:
            income = _minor(monthly_income, "monthly_income")
        else:
            income = None
    except ValueError as e:
        return {**missing, "status": "invalid_input", "reason": str(e)}
    if not isinstance(df, pd.DataFrame) or not {"customer_id", "date", "amount", "direction", "category"}.issubset(df.columns):
        return {**missing, "status": "ok", "feasible": None,
                "monthly_saving": math.ceil(goal/months), "reason": "تاریخچه تراکنش با ستون‌های لازم در دسترس نیست."}
    d = df.loc[df.customer_id.astype(str).eq(str(customer_id))].copy()
    d["date"] = pd.to_datetime(d.date, errors="coerce")
    d["amount"] = pd.to_numeric(d.amount, errors="coerce")
    d = d.dropna(subset=["date", "amount"])
    if d.empty:
        return {**missing, "status": "ok", "feasible": None,
                "monthly_saving": math.ceil(goal/months), "reason": "هیچ تراکنشی برای این مشتری موجود نیست."}
    cutoff = d.date.max().to_period("M")
    start = cutoff - 11
    d = d[d.date.dt.to_period("M") >= start].copy()
    observed_months = pd.period_range(d.date.min().to_period("M"), cutoff, freq="M")
    income_basis = "user_verified" if income is not None else "estimated_noninterest_inflow_not_salary"
    if income is None:
        deposits = d[d.direction.eq("credit") & ~d.category.eq("interest_income")]
        if deposits.empty:
            return {**missing, "status": "ok", "feasible": None, "monthly_saving": math.ceil(goal/months),
                    "income_basis": "not_available", "reason": "درآمد تاییدشده یا واریز غیرسودی قابل برآورد موجود نیست."}
        monthly = deposits.groupby(deposits.date.dt.to_period("M")).amount.sum()
        income = int(round(float(monthly.reindex(observed_months, fill_value=0).median())))
    saving = math.ceil(goal/months)
    commitments = _month_medians(d, list(MANDATORY), observed_months)
    required = sum(commitments.values())
    cap = income - saving
    feasible = cap >= required
    result: dict[str, int] = dict(commitments)
    # LP chooses the biggest possible priority-weighted retained spending
    # within the hard budget limit after protecting identified obligations.
    spending = d[d.direction.eq("debit") & ~d.category.isin(MANDATORY)]
    if not spending.empty and feasible:
        by_category = spending.groupby([spending.date.dt.to_period("M"), "category"]).amount.sum()
        options = sorted(spending.category.dropna().unique().astype(str))
        historic = np.array([float(by_category.xs(cat, level=1).reindex(observed_months, fill_value=0).median()) for cat in options])
        # Unknown is a real unlabeled bank-purpose category, still needs a budget.
        # Other categories have equal importance; priorities are a *suggestion*.
        weights = np.array([1.0 if cat == "unknown" else 2.0 for cat in options])
        solved = linprog(c=-weights, A_ub=np.ones((1, len(options))),
                         b_ub=[max(0, cap-required)],
                         bounds=[(0, max(0., float(v))) for v in historic], method="highs")
        if solved.success:
            floats = np.maximum(0., solved.x)
            integer = np.floor(floats).astype(int)  # floors can never breach the cap
            room = max(0, int(cap-required-integer.sum()))
            remaining = floats-integer
            for j in np.argsort(-remaining):
                if room <= 0 or remaining[j] <= 0:
                    break
                integer[j] += 1
                room -= 1
            result.update({k: int(v) for k, v in zip(options, integer)})
    # Keep contradictory recommendations visible, not silently 'fixed'.
    result["spending_cap"] = int(cap)
    monthly_capacity = income-required
    return {"status": "ok", "feasible": bool(feasible), "budget": result,
            "monthly_saving": int(saving), "income_basis": income_basis,
            "available_monthly_income_estimate": int(income), "known_commitments": commitments,
            "required_months_at_current_capacity": (int(math.ceil(goal/monthly_capacity)) if goal > 0 and monthly_capacity > 0 else (0 if goal == 0 else None)),
            "reason": ("هدف با تعهدات بانکی شناخته‌شده سازگار است؛ هزینه‌های ضروری خارج از این داده نامعلوم‌اند."
                       if feasible else "حتی با حفظ حداقل تعهدات مشاهده‌شده، هدف در این مدت قابل دستیابی نیست.")}
