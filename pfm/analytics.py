"""Descriptive analytics and customer-facing insights."""
from __future__ import annotations
import pandas as pd

from pfm.categories import label


def _customer_rows(df: pd.DataFrame, customer_id: str) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        raise TypeError("df must be a pandas DataFrame")
    if "customer_id" not in df.columns:
        raise ValueError("customer_id column is required")
    return df.loc[df["customer_id"].astype(str).eq(str(customer_id))].copy()


def monthly_summary(df: pd.DataFrame, customer_id: str) -> pd.DataFrame:
    """Return monthly totals by category and direction, in minor CZK units."""
    cols = ["month", "category", "total", "direction"]
    d = _customer_rows(df, customer_id)
    if d.empty:
        return pd.DataFrame(columns=cols)
    required = {"date", "amount", "direction", "category"}
    if not required.issubset(d.columns):
        raise ValueError(f"missing columns: {sorted(required - set(d.columns))}")
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["amount"] = pd.to_numeric(d["amount"], errors="coerce")
    d = d.dropna(subset=["date", "amount", "direction", "category"])
    d["month"] = d.date.dt.strftime("%Y-%m")
    out = (d.groupby(["month", "category", "direction"], as_index=False, observed=True)
             .amount.sum().rename(columns={"amount": "total"}))
    out["total"] = out["total"].round().astype("int64")
    return out[cols].sort_values(["month", "direction", "category"]).reset_index(drop=True)


def insights(df: pd.DataFrame, customer_id: str) -> list[str]:
    """Generate conservative Persian insights from observed bank-purpose categories."""
    s = monthly_summary(df, customer_id)
    if s.empty:
        return []
    messages: list[str] = []
    debit = s[s.direction.eq("debit")]
    if debit.empty:
        messages.append("در داده‌های موجود برداشت ثبت‌شده‌ای برای این مشتری وجود ندارد.")
        return messages
    months = sorted(debit.month.unique())
    latest = months[-1]
    current = debit[debit.month.eq(latest)].groupby("category").total.sum()
    prev_months = months[-4:-1]
    if prev_months:
        hist = (debit[debit.month.isin(prev_months)].groupby(["month", "category"]).total.sum()
                .groupby("category").mean())
        for cat, val in current.items():
            base = float(hist.get(cat, 0))
            if base > 0 and val > base * 1.2:
                pct = round((val / base - 1) * 100)
                messages.append(f"برداشت‌های دسته «{label(cat)}» در ماه {latest} حدود {pct}٪ بیشتر از میانگین سه ماه قبل بوده است؛ بررسی آن می‌تواند مفید باشد.")
    credits = s[s.direction.eq("credit")]
    if not credits.empty:
        cmonths = sorted(credits.month.unique())
        if len(cmonths) >= 2:
            a = float(credits[credits.month.eq(cmonths[-1])].total.sum())
            b = float(credits[credits.month.eq(cmonths[-2])].total.sum())
            if b > 0 and a < .8 * b:
                messages.append("مجموع واریزهای آخرین ماه نسبت به ماه قبل کاهش داشته است؛ پیش از تصمیم‌گیری، علت واریزها را بررسی کنید.")
    if not messages:
        messages.append("در داده‌های موجود تغییر برجسته‌ای نسبت به ماه‌های قبل مشاهده نشد؛ این نتیجه به معنی نبود ریسک مالی نیست.")
    return messages
