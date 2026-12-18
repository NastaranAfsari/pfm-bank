# checks that every module still follows the agreed interface (contract v2).
# run with:  pytest
import pytest

from pfm import analytics, anomaly, budget_optimizer, categorizer, forecast, health_score
from pfm.categories import CATEGORIES
from pfm.data import DATA, load_transactions


@pytest.fixture(scope="module")
def df():
    return load_transactions(DATA / "sample_transactions.csv")


@pytest.fixture(scope="module")
def cid(df):
    return df["customer_id"].iloc[0]


def test_sample_columns(df):
    expected = {"transaction_id", "customer_id", "date", "amount", "direction", "channel",
                "description", "balance_after", "category", "currency", "amount_unit"}
    assert expected.issubset(df.columns)
    assert df["transaction_id"].is_unique
    assert (df["amount"] > 0).all()
    assert set(df["direction"]) <= {"credit", "debit"}
    assert (df["currency"] == "CZK").all()


def test_categories_match_data(df):
    assert set(df["category"]).issubset(CATEGORIES)
    csv = DATA / "categories.csv"
    if csv.exists():
        import pandas as pd
        keys = set(pd.read_csv(csv, encoding="utf-8-sig")["category"])
        assert keys == set(CATEGORIES)


def test_categorizer(df):
    pred = categorizer.predict(df)
    assert len(pred) == len(df)
    assert set(pred).issubset(CATEGORIES)


def test_monthly_summary(df, cid):
    s = analytics.monthly_summary(df, cid)
    assert {"month", "category", "total"}.issubset(s.columns)


def test_insights(df, cid):
    msgs = analytics.insights(df, cid)
    assert isinstance(msgs, list)
    assert all(isinstance(m, str) for m in msgs)


def test_forecast(df, cid):
    f = forecast.forecast_cashflow(df, cid, months_ahead=3)
    assert len(f) == 3
    assert {"month", "income_pred", "expense_pred", "lower", "upper"}.issubset(f.columns)


def test_budget_needs_goal(df, cid):
    res = budget_optimizer.recommend_budget(df, cid, None, None)
    assert res["status"] == "needs_user_goal"


def test_budget_with_goal(df, cid):
    res = budget_optimizer.recommend_budget(df, cid, 3_000_000, 6)
    assert {"status", "feasible", "budget", "monthly_saving"}.issubset(res)
    assert isinstance(res["budget"], dict)


def test_anomaly(df, cid):
    a = anomaly.detect(df, cid)
    assert {"transaction_id", "score", "reason"}.issubset(a.columns)


def test_health_needs_inputs(df, cid):
    h = health_score.score(df, cid)
    assert h["status"] == "needs_inputs"
    assert h["score"] is None


def test_health_with_inputs(cid):
    # the 20-row sample is too short for a score, so use the full data
    full = load_transactions()
    h = health_score.score(full, cid, user_inputs={"verified_monthly_income_minor": 2_000_000,
                                                 "total_emergency_fund_minor": 5_000_000})
    assert 0 <= h["score"] <= 100
