import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pfm import analytics, anomaly, budget_optimizer, forecast, health_score  # noqa: E402
from pfm.categories import label  # noqa: E402
from pfm.data import load_customers, load_predictions, load_transactions  # noqa: E402

st.set_page_config(page_title="مدیریت مالی شخصی", page_icon="💰", layout="wide")

RTL_CSS = """
<style>
html, body, [class*="css"], .stMarkdown, .stText, p, h1, h2, h3, label {
    direction: rtl;
    text-align: right;
}
[data-testid="stSidebar"] { direction: rtl; }
[data-testid="stMetricValue"] { direction: rtl; text-align: right; font-size: 1.5rem; }
</style>
"""
st.markdown(RTL_CSS, unsafe_allow_html=True)

DIRECTION = {"credit": "واریز", "debit": "برداشت"}
INPUT_FIELDS = {
    "verified_monthly_income_minor": "درآمد ماهانه تأییدشده",
    "goal_amount_minor": "مبلغ هدف پس‌انداز",
    "goal_months": "مدت رسیدن به هدف (ماه)",
    "total_emergency_fund_minor": "کل صندوق اضطراری",
}


@st.cache_data
def get_data():
    return load_transactions(), load_customers(), load_predictions()


def money(minor):
    if minor is None or pd.isna(minor):
        return "—"
    return f"{minor / 100:,.2f} کرون"


def customer_title(cid, customers):
    if customers is None:
        return cid
    row = customers[customers["customer_id"] == cid]
    if row.empty:
        return cid
    r = row.iloc[0]
    sex = "زن" if r["sex"] == "F" else "مرد"
    return f"{cid} — {sex}، {r['age_at_1998_12_31']} ساله"


def user_inputs(cid):
    store = st.session_state.setdefault("inputs", {})
    return store.setdefault(cid, {k: None for k in INPUT_FIELDS})


df, customers, predictions = get_data()

# TODO(step 4): replace this selector with the real login page
ids = sorted(df["customer_id"].unique())
customer_id = st.sidebar.selectbox("مشتری (موقت)", ids, format_func=lambda c: customer_title(c, customers))
page = st.sidebar.radio(
    "بخش‌ها",
    ["داشبورد", "تراکنش‌ها", "اطلاعات تکمیلی", "بودجه و هدف", "پیش‌بینی",
     "نیازمند بررسی", "سلامت مالی", "مدیریت رضایت", "درباره داده"],
)

mine = df[df["customer_id"] == customer_id].copy()
mine["month"] = mine["date"].str[:7]
inputs = user_inputs(customer_id)

if page == "داشبورد":
    st.title("داشبورد جریان نقد")
    st.caption(f"بازه داده: {mine['date'].min()} تا {mine['date'].max()} · مبالغ به کرون چک")

    inflow = mine.loc[mine["direction"] == "credit", "amount"].sum()
    outflow = mine.loc[mine["direction"] == "debit", "amount"].sum()
    c1, c2, c3 = st.columns(3)
    c1.metric("کل واریزها", money(inflow))
    c2.metric("کل برداشت‌ها", money(outflow))
    c3.metric("آخرین مانده ثبت‌شده", money(mine["balance_after"].iloc[-1]))

    monthly = mine.pivot_table(index="month", columns="direction", values="amount",
                               aggfunc="sum", fill_value=0).reindex(columns=["credit", "debit"], fill_value=0)
    monthly = monthly / 100
    fig = go.Figure()
    fig.add_bar(x=monthly.index, y=monthly["credit"], name="واریز")
    fig.add_bar(x=monthly.index, y=-monthly["debit"], name="برداشت")
    fig.add_scatter(x=monthly.index, y=monthly["credit"] - monthly["debit"], name="خالص", mode="lines")
    fig.update_layout(barmode="relative", yaxis_title="کرون", xaxis_title="ماه", height=420)
    fig.update_xaxes(type="category")
    st.plotly_chart(fig, width="stretch")

    by_cat = mine[mine["direction"] == "debit"].groupby("category", as_index=False)["amount"].sum()
    by_cat["دسته"] = by_cat["category"].map(label)
    by_cat["کرون"] = by_cat["amount"] / 100
    st.subheader("برداشت‌ها بر اساس هدف عملیات")
    st.plotly_chart(px.pie(by_cat, names="دسته", values="کرون", hole=0.45), width="stretch")

    for msg in analytics.insights(df, customer_id):
        st.info(msg)

elif page == "تراکنش‌ها":
    st.title("تراکنش‌ها")
    years = sorted(mine["date"].str[:4].unique())
    year = st.selectbox("سال", years, index=len(years) - 1)
    view = mine[mine["date"].str.startswith(year)].copy()
    if predictions is not None:
        view = view.merge(predictions[["transaction_id", "predicted_category"]], on="transaction_id", how="left")
    table = pd.DataFrame({
        "تاریخ": view["date"],
        "نوع": view["direction"].map(DIRECTION),
        "مبلغ (کرون)": view["amount"] / 100,
        "هدف عملیات": view["category"].map(label),
    })
    if "predicted_category" in view:
        table["پیش‌بینی مدل"] = view["predicted_category"].map(label)
    st.dataframe(table, width="stretch", hide_index=True)

elif page == "اطلاعات تکمیلی":
    st.title("اطلاعات تکمیلی مشتری")
    st.caption("این اطلاعات در پرونده بانکی وجود ندارد و از خود مشتری گرفته می‌شود. مبالغ به کرون.")
    with st.form("inputs_form"):
        values = {}
        for key, title in INPUT_FIELDS.items():
            old = inputs.get(key)
            if key == "goal_months":
                values[key] = st.number_input(title, min_value=1, max_value=120, value=old, step=1)
            else:
                shown = old / 100 if old is not None else None
                values[key] = st.number_input(title, min_value=0.0, value=shown, step=100.0)
        if st.form_submit_button("ذخیره"):
            for key, val in values.items():
                if val is None:
                    inputs[key] = None
                elif key == "goal_months":
                    inputs[key] = int(val)
                else:
                    inputs[key] = int(round(val * 100))
            st.success("ذخیره شد.")

elif page == "بودجه و هدف":
    st.title("بودجه و هدف پس‌انداز")
    res = budget_optimizer.recommend_budget(
        df, customer_id, inputs["goal_amount_minor"], inputs["goal_months"],
        monthly_income=inputs["verified_monthly_income_minor"],
    )
    if res["status"] == "needs_user_goal":
        st.warning("برای محاسبه بودجه، مبلغ و مدت هدف را در بخش «اطلاعات تکمیلی» وارد کنید.")
    else:
        c1, c2 = st.columns(2)
        c1.metric("پس‌انداز لازم در ماه", money(res["monthly_saving"]))
        c2.metric("سقف خرج ماهانه", money(res["budget"].get("spending_cap")))
        if res["feasible"]:
            st.success("با این درآمد، رسیدن به هدف در این مدت شدنی است.")
        else:
            st.error("با درآمد فعلی این هدف در این مدت شدنی نیست؛ مدت را بیشتر کنید.")

elif page == "پیش‌بینی":
    st.title("پیش‌بینی جریان نقد")
    fc = forecast.forecast_cashflow(df, customer_id)
    hist = mine.pivot_table(index="month", columns="direction", values="amount",
                            aggfunc="sum", fill_value=0).reindex(columns=["credit", "debit"], fill_value=0)
    net = (hist["credit"] - hist["debit"]) / 100
    fig = go.Figure()
    fig.add_scatter(x=net.index, y=net.values, name="خالص واقعی", mode="lines")
    fig.add_scatter(x=fc["month"], y=(fc["income_pred"] - fc["expense_pred"]) / 100,
                    name="پیش‌بینی", mode="lines+markers", line={"dash": "dash"})
    fig.update_layout(yaxis_title="کرون", xaxis_title="ماه", height=420)
    fig.update_xaxes(type="category")
    st.plotly_chart(fig, width="stretch")
    table = pd.DataFrame({
        "ماه": fc["month"],
        "واریز پیش‌بینی‌شده": fc["income_pred"].map(money),
        "برداشت پیش‌بینی‌شده": fc["expense_pred"].map(money),
    })
    st.dataframe(table, hide_index=True)

elif page == "نیازمند بررسی":
    st.title("تراکنش‌های نیازمند بررسی")
    st.caption("تراکنش‌هایی که مبلغشان با الگوی همیشگی حساب فاصله زیادی دارد.")
    flags = anomaly.detect(df, customer_id)
    if flags.empty:
        st.success("موردی پیدا نشد.")
    else:
        flags = flags.merge(mine[["transaction_id", "date", "amount", "category"]], on="transaction_id")
        st.dataframe(pd.DataFrame({
            "تاریخ": flags["date"],
            "مبلغ (کرون)": flags["amount"] / 100,
            "هدف عملیات": flags["category"].map(label),
            "امتیاز": flags["score"],
            "علت": flags["reason"],
        }), width="stretch", hide_index=True)

elif page == "سلامت مالی":
    st.title("سلامت مالی")
    res = health_score.score(df, customer_id, user_inputs=inputs)
    if res["status"] == "needs_inputs":
        missing = "، ".join(INPUT_FIELDS[k] for k in res["missing"])
        st.warning(f"برای محاسبه امتیاز کامل این موارد را در «اطلاعات تکمیلی» وارد کنید: {missing}")
    else:
        st.metric("امتیاز سلامت مالی", f"{res['score']} از ۱۰۰")
    ratio = res["components"].get("cash_surplus_ratio")
    if ratio is not None:
        st.metric("نسبت مازاد نقد (خالص به واریزها)", f"{ratio:.1%}")

elif page == "مدیریت رضایت":
    st.title("مدیریت رضایت")
    st.caption("در مرحله بعد اضافه می‌شود.")

elif page == "درباره داده":
    st.title("درباره داده")
    st.markdown(
        "داده این سامانه از مجموعه داده بانکی **Berka** (چالش پژوهشی PKDD'99) است که توسط "
        "Petr Berka و Marta Sochorova منتشر شده است. این داده تراکنش‌های واقعی و ناشناس‌شده "
        "مشتریان یک بانک در جمهوری چک را در بر دارد."
    )
    st.markdown(
        f"- تعداد مشتریان نمایشی: {df['customer_id'].nunique()}\n"
        f"- تعداد تراکنش‌ها: {len(df):,}\n"
        f"- بازه زمانی: {df['date'].min()} تا {df['date'].max()}\n"
        "- واحد پول: کرون چک (CZK)\n"
        "- دسته‌بندی: هدف ثبت‌شده عملیات در بانک"
    )
