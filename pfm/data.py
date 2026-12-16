# shared loading helpers - csv files from person 1 start with a BOM, so always use utf-8-sig
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

CURRENCY = "CZK"


def load_transactions(path=None):
    if path is None:
        full = DATA / "transactions.csv"
        path = full if full.exists() else DATA / "sample_transactions.csv"
    df = pd.read_csv(path, encoding="utf-8-sig",
                     dtype={"customer_id": "string", "transaction_id": "string",
                            "is_anomaly": "Int64", "mcc": "string", "time": "string"})
    return df


def load_customers():
    path = DATA / "customers.csv"
    if not path.exists():
        return None
    return pd.read_csv(path, encoding="utf-8-sig", dtype={"customer_id": "string"})


def load_predictions():
    path = DATA / "predictions.csv"
    if not path.exists():
        return None
    return pd.read_csv(path, encoding="utf-8-sig", dtype={"transaction_id": "string"})


def to_czk(minor):
    # amounts are integer hundredths of a koruna
    return minor / 100
