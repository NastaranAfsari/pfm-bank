"""
Simple rule-based product offers. Only shown when the customer
has given the "offers" consent.
"""
import pandas as pd


def _last_year(df, customer_id):
    d = df[df["customer_id"] == customer_id].copy()
    if d.empty:
        return d
    d["date"] = pd.to_datetime(d["date"])
    start = d["date"].max() - pd.DateOffset(months=12)
    return d[d["date"] > start]


def suggest(df, customer_id):
    d = _last_year(df, customer_id)
    if d.empty:
        return []

    offers = []
    months = d["date"].dt.to_period("M").nunique()
    inflow = d.loc[d["direction"] == "credit", "amount"].sum()
    outflow = d.loc[d["direction"] == "debit", "amount"].sum()
    surplus = (inflow - outflow) / months

    if surplus > 0:
        offers.append({
            "product": "سپرده سرمایه‌گذاری کوتاه‌مدت",
            "reason": f"در ۱۲ ماه اخیر به طور میانگین ماهانه {surplus / 100:,.0f} کرون مازاد داشته‌اید.",
        })
    else:
        offers.append({
            "product": "طرح پس‌انداز خودکار",
            "reason": "در ۱۲ ماه اخیر برداشت‌های شما از واریزها بیشتر بوده است؛ "
                      "انتقال خودکار مبلغی کوچک در ابتدای هر ماه به پس‌انداز کمک می‌کند.",
        })

    overdraft = (d["category"] == "overdraft_interest").sum()
    if overdraft:
        offers.append({
            "product": "سرویس هشدار کاهش موجودی",
            "reason": f"در ۱۲ ماه اخیر {overdraft} بار بهره مانده منفی پرداخت کرده‌اید.",
        })

    if not (d["category"] == "insurance_payment").any():
        offers.append({
            "product": "بیمه",
            "reason": "در ۱۲ ماه اخیر پرداخت حق بیمه‌ای در حساب شما ثبت نشده است.",
        })
    return offers
