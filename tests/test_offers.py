import pandas as pd

from pfm import offers


def make(rows):
    df = pd.DataFrame(rows, columns=["customer_id", "date", "amount", "direction", "category"])
    df["customer_id"] = "C1"
    return df


def products(df):
    return [o["product"] for o in offers.suggest(df, "C1")]


def test_surplus_gets_deposit_offer():
    df = make([
        ("C1", "1998-01-05", 100_000, "credit", "pension_income"),
        ("C1", "1998-01-20", 40_000, "debit", "household_payment"),
        ("C1", "1998-02-20", 5_000, "debit", "insurance_payment"),
    ])
    assert products(df) == ["سپرده سرمایه‌گذاری کوتاه‌مدت"]


def test_deficit_overdraft_and_no_insurance():
    df = make([
        ("C1", "1998-01-05", 10_000, "credit", "pension_income"),
        ("C1", "1998-01-20", 40_000, "debit", "household_payment"),
        ("C1", "1998-01-31", 300, "debit", "overdraft_interest"),
    ])
    assert products(df) == ["طرح پس‌انداز خودکار", "سرویس هشدار کاهش موجودی", "بیمه"]


def test_only_last_12_months_count():
    df = make([
        ("C1", "1996-03-20", 9_000, "debit", "insurance_payment"),  # too old
        ("C1", "1998-12-05", 100_000, "credit", "pension_income"),
    ])
    assert "بیمه" in products(df)


def test_unknown_customer():
    df = make([("C1", "1998-01-05", 100, "credit", "pension_income")])
    assert offers.suggest(df, "nobody") == []
