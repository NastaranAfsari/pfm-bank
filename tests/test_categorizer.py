import pandas as pd

from pfm import categorizer
from pfm.data import DATA


def test_saved_model_on_heldout_accounts():
    test = pd.read_csv(DATA / "purpose_classifier_test.csv", encoding="utf-8-sig")
    pred = categorizer.predict(test)
    assert (pred == test.category).mean() >= 0.9


def test_probability_range():
    test = pd.read_csv(DATA / "purpose_classifier_test.csv", encoding="utf-8-sig").head(20)
    p = categorizer.predict_proba(test)
    assert p.between(0, 1).all()
