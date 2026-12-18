import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jdatetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# on Streamlit Cloud the keys come from the app's Secrets settings
try:
    for _name in ("PFM_SECRET_KEY", "PFM_DEMO_PASSWORD"):
        if _name in st.secrets and _name not in os.environ:
            os.environ[_name] = st.secrets[_name]
except FileNotFoundError:
    pass  # no secrets.toml locally

import auth_ui  # noqa: E402
from pfm import analytics, anomaly, budget_optimizer, forecast, health_score, offers  # noqa: E402
from pfm import ledger as consent  # noqa: E402
from pfm.categories import label  # noqa: E402
from pfm.data import load_customers, load_predictions, load_transactions  # noqa: E402
from pfm.security import LoginGuard  # noqa: E402
from pfm.users import DEFAULT_PATH as USERS_PATH  # noqa: E402
from pfm.users import UserStore  # noqa: E402

st.set_page_config(page_title="مدیریت مالی شخصی", page_icon="💰", layout="wide")

RTL_CSS = """
<style>
html, body, [class*="css"], .stMarkdown, .stText, p, h1, h2, h3, label, li {
    direction: rtl;
    text-align: right;
}
[data-testid="stSidebar"] { direction: rtl; }
[data-testid="stMetricValue"] { direction: rtl; text-align: right; font-size: 1.5rem; }
[data-testid="stTextInput"] input { direction: ltr; text-align: left; }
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


SESSION_TIMEOUT = 15 * 60  # seconds without activity
IRAN_TZ = timezone(timedelta(hours=3, minutes=30))
DEMO_USER = "demo"
DEMO_PASSWORD = os.environ.get("PFM_DEMO_PASSWORD", "Demo1404")
DEMO_CUSTOMER = "BK_C3745"

PAGE_SCOPE = {
    "داشبورد": "analytics",
    "تراکنش‌ها": "analytics",
    "نیازمند بررسی": "analytics",
    "سلامت مالی": "analytics",
    "بودجه و هدف": "forecast",
    "پیش‌بینی": "forecast",
    "پیشنهادها": "offers",
}
PAGES = ["داشبورد", "تراکنش‌ها", "اطلاعات تکمیلی", "بودجه و هدف", "پیش‌بینی",
         "نیازمند بررسی", "سلامت مالی", "پیشنهادها", "مدیریت رضایت", "امنیت حساب", "درباره داده"]


@st.cache_data
def get_data():
    return load_transactions(), load_customers(), load_predictions()


@st.cache_resource
def ledger_lock():
    return threading.Lock()


def open_ledger():
    # read from disk on every use, so "verify" checks the real file
    return consent.ConsentLedger(consent.DEFAULT_PATH)


@st.cache_resource
def get_store():
    store = UserStore(USERS_PATH)
    if not store.exists(DEMO_USER):
        store.create(DEMO_USER, DEMO_PASSWORD, DEMO_CUSTOMER, demo=True)
        store.save_inputs(DEMO_USER, {
            "verified_monthly_income_minor": 2_200_000,
            "goal_amount_minor": 3_000_000,
            "goal_months": 12,
            "total_emergency_fund_minor": 4_000_000,
        })
    # the demo account starts with two consents, so its pages are ready to see
    with ledger_lock():
        ledger = open_ledger()
        if not ledger.history(DEMO_CUSTOMER):
            ledger.add(DEMO_CUSTOMER, "grant", "analytics")
            ledger.add(DEMO_CUSTOMER, "grant", "forecast")
    return store


@st.cache_resource
def get_guard():
    # one guard for the whole server, so failed attempts count across sessions
    return LoginGuard(max_attempts=5, lock_seconds=300)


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


def slash_dates(text):
    # inside persian text "1998-12-31" is shown as "31-12-1998" by the browser,
    # with slashes the date keeps its order: 1998/12/31
    return re.sub(r"\b(\d{4})-(\d{2})(?:-(\d{2}))?\b",
                  lambda m: "/".join(g for g in m.groups() if g), str(text))


def to_jalali(iso_time):
    if not iso_time:
        return "—"
    t = datetime.fromisoformat(iso_time).astimezone(IRAN_TZ).replace(tzinfo=None)
    return jdatetime.datetime.fromgregorian(datetime=t).strftime("%Y/%m/%d %H:%M")


def logout(notice=None):
    st.session_state.clear()
    if notice:
        st.session_state["notice"] = notice


def go_to(page):
    st.session_state["page"] = page


def require(scope):
    if not consents[scope]:
        st.warning(f"برای استفاده از این بخش، رضایت «{consent.SCOPES[scope]}» لازم است.")
        st.button("رفتن به مدیریت رضایت", on_click=go_to, args=("مدیریت رضایت",))
        st.stop()


df, customers, predictions = get_data()
store = get_store()
guard = get_guard()

# ---------- login ----------

user = st.session_state.get("user")
if user is None or not store.exists(user):
    ids = sorted(df["customer_id"].unique())
    auth_ui.login_page(store, guard, ids, lambda c: customer_title(c, customers), DEMO_PASSWORD)
    st.stop()

now = time.time()
if now - st.session_state.get("last_seen", now) > SESSION_TIMEOUT:
    logout("به دلیل عدم فعالیت، از حساب خارج شدید. دوباره وارد شوید.")
    st.rerun()
st.session_state["last_seen"] = now

if not store.has_2fa(user) and not store.is_demo(user):
    auth_ui.setup_2fa_page(store, user)
    st.stop()

customer_id = store.customer_id(user)
consents = open_ledger().current_consents(customer_id)

st.sidebar.markdown(f"**{user}**  \n{customer_title(customer_id, customers)}")
st.sidebar.caption(f"آخرین ورود قبلی: {to_jalali(st.session_state.get('previous_login'))}")
page = st.sidebar.radio("بخش‌ها", PAGES, key="page")
st.sidebar.button("خروج", on_click=logout)

mine = df[df["customer_id"] == customer_id].copy()
mine["month"] = mine["date"].str[:7]
inputs = store.get_inputs(user)

if page in PAGE_SCOPE:
    require(PAGE_SCOPE[page])

if page == "داشبورد":
    st.title("داشبورد جریان نقد")
    st.caption(slash_dates(f"بازه داده: {mine['date'].min()} تا {mine['date'].max()} · مبالغ به کرون چک"))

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
        st.info(slash_dates(msg))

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
    st.caption("این اطلاعات در پرونده بانکی وجود ندارد و از خود مشتری گرفته می‌شود. مبالغ به کرون است و اطلاعات به صورت رمزنگاری‌شده ذخیره می‌شود.")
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
            store.save_inputs(user, inputs)
            st.success("ذخیره شد.")

elif page == "بودجه و هدف":
    st.title("بودجه و هدف پس‌انداز")
    res = budget_optimizer.recommend_budget(
        df, customer_id, inputs["goal_amount_minor"], inputs["goal_months"],
        monthly_income=inputs["verified_monthly_income_minor"],
    )
    if res["status"] == "needs_user_goal":
        st.warning("برای محاسبه بودجه، مبلغ و مدت هدف را در بخش «اطلاعات تکمیلی» وارد کنید.")
    elif res["status"] != "ok":
        st.warning("ورودی بودجه معتبر نیست؛ مبلغ، مدت و درآمد را بررسی کنید.")
    else:
        c1, c2 = st.columns(2)
        c1.metric("پس‌انداز لازم در ماه", money(res["monthly_saving"]))
        cap = res["budget"].get("spending_cap")
        c2.metric("سقف خرج ماهانه", money(max(0, cap) if cap is not None else None))
        if res.get("income_basis") == "estimated_noninterest_inflow_not_salary":
            st.caption("مبنای محاسبه، برآورد واریزهای غیرسودی است؛ درآمد قطعی نیست.")
        if res["feasible"] is True:
            st.success("هدف با تعهدات مشاهده‌شده سازگار است؛ سایر هزینه‌های ضروری ممکن است در داده ثبت نشده باشند.")
        elif res["feasible"] is False:
            st.error(res.get("reason", "هدف در این مدت شدنی نیست."))
            duration = res.get("required_months_at_current_capacity")
            if duration is not None:
                st.info(f"حداقل مدت برآوردی با ظرفیت فعلی: {duration} ماه")
        else:
            st.warning(res.get("reason", "اطلاعات برای ارزیابی امکان‌پذیری کافی نیست."))
        envelopes = {k: v for k, v in res["budget"].items() if k != "spending_cap"}
        if envelopes:
            st.dataframe(pd.DataFrame({"هدف عملیات": [label(k) for k in envelopes],
                                       "سقف یا تعهد (کرون)": [v / 100 for v in envelopes.values()]}), hide_index=True)

elif page == "پیش‌بینی":
    st.title("پیش‌بینی جریان نقد")
    st.caption("برآورد سه ماه پس از آخرین تاریخچه موجود؛ این صفحه آزمون تاریخی مدل نیست. واریز معادل حقوق قطعی نیست.")
    fc = forecast.forecast_cashflow(df, customer_id)
    if fc.empty:
        st.warning("تاریخچه کافی برای پیش‌بینی موجود نیست.")
        st.stop()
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
        "جریان خالص پیش‌بینی‌شده": (fc["income_pred"] - fc["expense_pred"]).map(money),
        "کران پایین خالص": fc["lower"].map(money),
        "کران بالای خالص": fc["upper"].map(money),
        "روش": fc["method"],
    })
    st.dataframe(table, hide_index=True)
    st.caption("کران‌ها در صورت وجود از خطاهای آموزش به دست آمده‌اند و بازه اطمینان تضمین‌شده نیستند.")

elif page == "نیازمند بررسی":
    st.title("تراکنش‌های نیازمند بررسی")
    st.caption("تراکنش‌هایی که مبلغشان با الگوی همیشگی حساب فاصله زیادی دارد.")
    all_results = anomaly.detect(df, customer_id)
    flags = all_results.loc[all_results["flag"].eq(True)].copy()
    st.caption("پرچم آماری به معنی تقلب قطعی نیست؛ موارد بدون سابقه کافی نیز ممکن است امتیاز نداشته باشند.")
    if flags.empty:
        st.info("در موارد قابل امتیازدهی پرچمی پیدا نشد؛ این نتیجه تضمین نبود ناهنجاری نیست.")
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
        known = [INPUT_FIELDS[k] for k in res["missing"] if k in INPUT_FIELDS]
        if known:
            st.warning("برای محاسبه امتیاز کامل در «اطلاعات تکمیلی» وارد کنید: " + "، ".join(known))
        else:
            st.warning("تاریخچه کافی برای محاسبه امتیاز موجود نیست.")
    elif res["status"] != "ok" or res["score"] is None:
        st.warning("درآمد باید مثبت و صندوق اضطراری نامنفی باشد؛ امتیاز محاسبه نشد.")
    else:
        st.metric("امتیاز سلامت مالی", f"{res['score']} از ۱۰۰")
        names = {"monthly_surplus": "ظرفیت مازاد ماهانه", "emergency_buffer": "پوشش صندوق اضطراری",
                 "observed_loan_burden": "شاخص معکوس فشار قسط"}
        st.dataframe(pd.DataFrame({"شاخص": [names.get(k, k) for k in res["components"]],
                                   "امتیاز مؤلفه از ۱۰۰": [round(v * 100, 1) for v in res["components"].values()]}), hide_index=True)
    st.caption(res.get("disclaimer", "این شاخص آموزشی است و رتبه اعتباری نیست."))

elif page == "پیشنهادها":
    st.title("پیشنهاد محصولات بانکی")
    st.caption("این پیشنهادها بر اساس تراکنش‌های ۱۲ ماه اخیر حساب شما ساخته شده‌اند.")
    items = offers.suggest(df, customer_id)
    if not items:
        st.info("در حال حاضر پیشنهادی برای شما وجود ندارد.")
    for item in items:
        with st.container(border=True):
            st.markdown(f"**{item['product']}**")
            st.caption(item["reason"])

elif page == "مدیریت رضایت":
    st.title("مدیریت رضایت")
    st.caption("مشخص کنید داده‌های حساب شما برای چه کارهایی استفاده شود. هر تغییر در دفتر "
               "زنجیره‌ای رضایت ثبت می‌شود و قابل ویرایش یا حذف نیست.")
    with st.form("consents"):
        choice = {scope: st.toggle(title, value=consents[scope]) for scope, title in consent.SCOPES.items()}
        submitted = st.form_submit_button("ثبت", type="primary")
    if submitted:
        changed = [scope for scope in consent.SCOPES if choice[scope] != consents[scope]]
        if changed:
            with ledger_lock():
                ledger = open_ledger()
                for scope in changed:
                    ledger.add(customer_id, "grant" if choice[scope] else "revoke", scope)
            consents.update(choice)
            st.success(f"{len(changed)} تغییر در دفتر رضایت ثبت شد.")
        else:
            st.info("تغییری انجام نشد.")

    ledger = open_ledger()
    st.subheader("سابقه رضایت‌های شما")
    history = ledger.history(customer_id)
    if not history:
        st.caption("هنوز رضایتی ثبت نشده است.")
    else:
        st.dataframe(pd.DataFrame({
            "زمان": [to_jalali(b["timestamp"]) for b in history],
            "کاربرد": [consent.SCOPES[b["scope"]] for b in history],
            "اقدام": ["اعطا" if b["action"] == "grant" else "لغو" for b in history],
            "شماره بلوک": [b["index"] for b in history],
            "هش بلوک": [b["hash"][:16] + "…" for b in history],
        }).iloc[::-1], width="stretch", hide_index=True)

    st.subheader("بررسی صحت دفتر")
    st.caption("هر بلوک هش بلوک قبلی را در خود دارد؛ اگر رکوردی تغییر کند، زنجیره از همان‌جا نامعتبر می‌شود.")
    if st.button("بررسی زنجیره"):
        bad = ledger.find_tampered()
        if bad is None:
            st.success(f"زنجیره سالم است؛ {len(ledger.chain)} بلوک بررسی شد.")
        else:
            st.error(f"دفتر دستکاری شده است؛ اولین بلوک نامعتبر: {bad}")
    st.caption(f"هش آخرین بلوک: `{ledger.chain[-1]['hash']}`")

elif page == "امنیت حساب":
    st.title("امنیت حساب")
    c1, c2 = st.columns(2)
    c1.metric("ورود دومرحله‌ای", "فعال" if store.has_2fa(user) else "غیرفعال")
    c2.metric("آخرین ورود قبلی", to_jalali(st.session_state.get("previous_login")))
    st.caption(f"پس از {SESSION_TIMEOUT // 60} دقیقه عدم فعالیت، به صورت خودکار از حساب خارج می‌شوید.")

    st.subheader("تغییر رمز عبور")
    if store.is_demo(user):
        st.info("تغییر رمز عبور برای حساب نمایشی غیرفعال است.")
    else:
        with st.form("change_password", clear_on_submit=True):
            old = st.text_input("رمز عبور فعلی", type="password")
            new = st.text_input("رمز عبور جدید", type="password")
            new2 = st.text_input("تکرار رمز عبور جدید", type="password")
            submitted = st.form_submit_button("تغییر رمز")
        if submitted:
            if new != new2:
                st.error("تکرار رمز عبور با خود رمز یکسان نیست.")
            else:
                try:
                    store.change_password(user, old, new)
                    st.success("رمز عبور تغییر کرد.")
                except ValueError as e:
                    st.error(str(e))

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
        f"- بازه زمانی: {slash_dates(df['date'].min())} تا {slash_dates(df['date'].max())}\n"
        "- واحد پول: کرون چک (CZK)\n"
        "- دسته‌بندی: هدف ثبت‌شده عملیات در بانک"
    )
