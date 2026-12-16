# TEMPORARY STUB - person 1 replaces this file with the real model wrapper.
# keep the function signatures exactly the same.
import pandas as pd


def train(df):
    return None


def load_model(path="models/bank_purpose_baseline.joblib"):
    return None


def predict(df):
    # for now just return the reference category from the bank code
    return df["category"].fillna("unknown").rename("category")
