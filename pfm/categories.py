# bank purpose categories (contract v2, same keys as data/categories.csv)
# kind: income / expense / fee / unknown

CATEGORIES = {
    "pension_income": ("مستمری بازنشستگی", "income"),
    "interest_income": ("سود سپرده", "income"),
    "household_payment": ("پرداخت خانوار", "expense"),
    "loan_payment": ("قسط وام", "expense"),
    "insurance_payment": ("حق بیمه", "expense"),
    "bank_fee": ("کارمزد بانکی", "fee"),
    "overdraft_interest": ("بهره مانده منفی", "fee"),
    "unknown": ("هدف نامشخص", "unknown"),
}


def label(key):
    return CATEGORIES.get(key, CATEGORIES["unknown"])[0]


def kind(key):
    return CATEGORIES.get(key, CATEGORIES["unknown"])[1]
