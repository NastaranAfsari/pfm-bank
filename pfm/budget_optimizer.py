# TEMPORARY STUB - person 2 replaces this file. keep the signatures.


def recommend_budget(df, customer_id, goal_amount, goal_months, monthly_income=None):
    if goal_amount is None or not goal_months:
        return {"status": "needs_user_goal", "feasible": None, "budget": {}, "monthly_saving": None}

    d = df[(df["customer_id"] == customer_id) & (df["direction"] == "credit")]
    months = d["date"].str[:7].nunique() or 1
    income = monthly_income if monthly_income is not None else d["amount"].sum() / months
    saving = -(-goal_amount // goal_months)  # ceil
    cap = int(income - saving)
    return {"status": "ok", "feasible": cap > 0, "budget": {"spending_cap": cap},
            "monthly_saving": int(saving)}
