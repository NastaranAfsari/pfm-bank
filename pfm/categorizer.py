# bank purpose classifier
# labels are the bank's own purpose codes (k_symbol). the model never gets
# those codes as input, only amount, direction, operation type and date parts.
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.pipeline import make_pipeline

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "bank_purpose_baseline.joblib"

_cache = {}


def features(df):
    # same features as scripts/train_purpose_classifier.py
    return [
        {
            "log_amount": float(np.log1p(r.amount)),
            "direction": str(r.direction),
            "operation": str(r.operation),
            "month_number": int(r.month_number),
            "day_of_month": int(r.day_of_month),
        }
        for r in df.itertuples()
    ]


def train(df):
    model = make_pipeline(
        DictVectorizer(),
        RandomForestClassifier(n_estimators=100, max_depth=14, min_samples_leaf=3,
                               random_state=42, n_jobs=2, class_weight="balanced"),
    )
    model.fit(features(df), df["category"])
    return model


def load_model(path=MODEL_PATH):
    path = Path(path)
    if not path.exists():
        return None
    if path not in _cache:
        _cache[path] = joblib.load(path)
    return _cache[path]


def predict(df, model=None):
    model = model or load_model()
    if model is None:
        # no trained model available: fall back to the bank's reference code
        return df["category"].fillna("unknown").rename("category")
    return pd.Series(model.predict(features(df)), index=df.index, name="category")


def predict_proba(df, model=None):
    # highest class probability for each row (raw forest score, not calibrated)
    model = model or load_model()
    if model is None:
        return None
    return pd.Series(model.predict_proba(features(df)).max(axis=1), index=df.index,
                     name="probability")
