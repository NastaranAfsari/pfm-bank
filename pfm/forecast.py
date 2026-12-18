"""Leakage-safe monthly inflow/outflow forecasts for Berka (integer 0.01 CZK).

API contract: forecast_cashflow(df, customer_id, months_ahead=3)
Required output columns: month, income_pred, expense_pred, lower, upper.
Bounds are empirical training-only error bands for *net* cash flow; they are not
formal confidence intervals. The module never uses forecast_test.csv to fit or
choose a method.
"""
from __future__ import annotations

import warnings
import numpy as np
import pandas as pd

METHODS = ("MA3", "HoltWinters_add12")


def _monthly(df: pd.DataFrame, customer_id: str) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or "customer_id" not in df:
        raise ValueError("DataFrame with customer_id column is required")
    g = df.loc[df.customer_id.astype(str).eq(str(customer_id))].copy()
    if g.empty:
        return pd.DataFrame(columns=["month", "income", "expense"])
    if {"month", "credit_total", "debit_total"}.issubset(g.columns):
        g["month"] = pd.to_datetime(g.month.astype(str), format="%Y-%m", errors="coerce").dt.to_period("M")
        g["income"] = pd.to_numeric(g.credit_total, errors="coerce")
        g["expense"] = pd.to_numeric(g.debit_total, errors="coerce")
        g = g.dropna(subset=["month", "income", "expense"])
        grouped = g.groupby("month")[["income", "expense"]].sum()
    elif {"date", "amount", "direction"}.issubset(g.columns):
        g["date"] = pd.to_datetime(g.date, errors="coerce")
        g["amount"] = pd.to_numeric(g.amount, errors="coerce")
        g = g.dropna(subset=["date", "amount"])
        g["month"] = g.date.dt.to_period("M")
        g["income"] = np.where(g.direction.eq("credit"), g.amount, 0)
        g["expense"] = np.where(g.direction.eq("debit"), g.amount, 0)
        grouped = g.groupby("month")[["income", "expense"]].sum()
    elif {"month", "net_cashflow"}.issubset(g.columns):
        # Legacy callers may supply net-only monthly data. Gross income and
        # expense CANNOT be inferred from that; leave them unknown.
        g["month"] = pd.to_datetime(g.month.astype(str), format="%Y-%m", errors="coerce").dt.to_period("M")
        g["net_cashflow"] = pd.to_numeric(g.net_cashflow, errors="coerce")
        g = g.dropna(subset=["month", "net_cashflow"])
        grouped = g.groupby("month")[["net_cashflow"]].sum()
        full = pd.period_range(grouped.index.min(), grouped.index.max(), freq="M")
        return grouped.reindex(full, fill_value=0).rename_axis("month").reset_index()
    else:
        raise ValueError("Expected monthly credit/debit, net_cashflow, or transaction amounts")
    if grouped.empty:
        return pd.DataFrame(columns=["month", "income", "expense"])
    if (grouped.to_numpy() < 0).any():
        raise ValueError("Negative inflow/outflow totals are invalid")
    # The source contains complete months; inserting missing calendar months makes
    # the explicit assumption that no listed transactions means zero for that month.
    full = pd.period_range(grouped.index.min(), grouped.index.max(), freq="M")
    grouped = grouped.reindex(full, fill_value=0)
    grouped.index.name = "month"
    return grouped.reset_index()


def _ma3(y: np.ndarray, horizon: int) -> np.ndarray:
    values = list(map(float, y))
    out = []
    for _ in range(horizon):
        pred = float(np.mean(values[-min(3, len(values)):]))
        pred = max(0., pred)
        out.append(pred)
        values.append(pred)  # recursive; future observations are never read
    return np.asarray(out)


def _hw(y: np.ndarray, horizon: int) -> np.ndarray:
    # A full two-season history is needed for sensible 12-month seasonality.
    if len(y) < 24:
        raise ValueError("Holt-Winters requires at least 24 training months")
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        model = ExponentialSmoothing(
            y.astype(float), trend="add", damped_trend=True,
            seasonal="add", seasonal_periods=12,
            initialization_method="estimated"
        )
        fit = model.fit(optimized=True, use_brute=False)
        prediction = np.asarray(fit.forecast(horizon), dtype=float)
    if not np.all(np.isfinite(prediction)):
        raise ValueError("Non-finite Holt-Winters forecast")
    return np.maximum(prediction, 0.)


def _predict(x: np.ndarray, horizon: int, method: str) -> np.ndarray:
    return _hw(x, horizon) if method == "HoltWinters_add12" else _ma3(x, horizon)


def _training_validation(inc: np.ndarray, exp: np.ndarray) -> tuple[str, np.ndarray]:
    """Select method using rolling 3-step origins wholly inside training period."""
    n = len(inc)
    if n < 27:
        return "MA3", np.array([], dtype=float)
    origins = list(range(max(24, n - 15), n - 2, 3))
    validations: dict[str, list[float]] = {}
    for method in METHODS:
        errors = []
        for origin in origins:
            try:
                pred_inc = _predict(inc[:origin], 3, method)
                pred_exp = _predict(exp[:origin], 3, method)
            except (ValueError, FloatingPointError, ArithmeticError, np.linalg.LinAlgError):
                errors = []
                break
            actual_net = inc[origin:origin+3] - exp[origin:origin+3]
            predicted_net = pred_inc - pred_exp
            errors.extend(np.abs(actual_net - predicted_net).tolist())
        if errors:
            validations[method] = errors
    if not validations:
        return "MA3", np.array([], dtype=float)
    method = min(validations, key=lambda m: (float(np.mean(validations[m])), METHODS.index(m)))
    return method, np.asarray(validations[method], dtype=float)


def forecast_cashflow(df: pd.DataFrame, customer_id: str, months_ahead: int = 3) -> pd.DataFrame:
    """Predict monthly deposits and withdrawals separately (all integer minor CZK).

    ``lower``/``upper`` bound *net_cashflow_pred*, formed with the 90th percentile
    of absolute rolling-training errors. They are indicative empirical bands,
    *not* calibrated 90% statistical coverage or a balance forecast.
    """
    if not isinstance(months_ahead, (int, np.integer)) or not 1 <= int(months_ahead) <= 36:
        raise ValueError("months_ahead must be an integer from 1 to 36")
    cols = ["month", "income_pred", "expense_pred", "lower", "upper", "net_cashflow_pred", "method", "interval_note"]
    hist = _monthly(df, customer_id)
    if hist.empty:
        return pd.DataFrame(columns=cols)
    if "net_cashflow" in hist.columns and "income" not in hist.columns:
        y = hist.net_cashflow.to_numpy(dtype=float)
        rolling = list(map(float, y))
        rows = []
        for k in range(int(months_ahead)):
            net = int(round(float(np.mean(rolling[-min(3, len(rolling)):]))))
            rolling.append(net)
            rows.append({"month": str(hist.month.iloc[-1] + k + 1),
                         "income_pred": None, "expense_pred": None, "lower": None, "upper": None,
                         "net_cashflow_pred": net, "method": "MA3_net_only",
                         "interval_note": "cannot_decompose_net_only_data"})
        return pd.DataFrame(rows, columns=cols)
    inc = hist.income.to_numpy(dtype=float)
    exp = hist.expense.to_numpy(dtype=float)
    method, val_errors = _training_validation(inc, exp)
    try:
        pin = _predict(inc, int(months_ahead), method)
        pex = _predict(exp, int(months_ahead), method)
    except (ValueError, FloatingPointError, ArithmeticError, np.linalg.LinAlgError):
        method = "MA3"
        pin, pex = _ma3(inc, int(months_ahead)), _ma3(exp, int(months_ahead))
        val_errors = np.array([], dtype=float)  # old model residuals no longer apply
    margin = float(np.quantile(val_errors, .9)) if len(val_errors) >= 9 else None
    last = hist.month.iloc[-1]
    rows = []
    for k in range(int(months_ahead)):
        i, e = int(round(pin[k])), int(round(pex[k]))
        net = i - e
        rows.append({
            "month": str(last + k + 1), "income_pred": i, "expense_pred": e,
            "lower": int(np.floor(net - margin)) if margin is not None else None,
            "upper": int(np.ceil(net + margin)) if margin is not None else None,
            "net_cashflow_pred": net, "method": method,
            "interval_note": "training_empirical_not_formal_CI" if margin is not None else "unavailable_insufficient_validation"
        })
    return pd.DataFrame(rows, columns=cols)
