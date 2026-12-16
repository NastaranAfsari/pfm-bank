"""Login, sign-up and two-factor setup screens."""
import io
import time

import qrcode
import streamlit as st

from pfm import security
from pfm.users import normalize


def qr_png(text):
    buf = io.BytesIO()
    qrcode.make(text).save(buf)
    return buf.getvalue()


def finish_login(store, guard, name):
    guard.record_success(name)
    st.session_state.pop("pending_2fa", None)
    st.session_state["user"] = name
    st.session_state["previous_login"] = store.mark_login(name)
    st.session_state["last_seen"] = time.time()
    st.rerun()


def login_form(store, guard):
    with st.form("login"):
        username = st.text_input("نام کاربری")
        password = st.text_input("رمز عبور", type="password")
        submitted = st.form_submit_button("ورود", type="primary")
    if not submitted:
        return

    name = normalize(username)
    if guard.is_locked(name):
        st.error(f"به دلیل تلاش‌های ناموفق، ورود به این حساب تا {guard.seconds_left(name)} ثانیه دیگر ممکن نیست.")
        return
    if not store.authenticate(name, password):
        guard.record_failure(name)
        # same message for wrong username and wrong password
        st.error("نام کاربری یا رمز عبور اشتباه است.")
        return
    if store.has_2fa(name):
        st.session_state["pending_2fa"] = name
        st.rerun()
    finish_login(store, guard, name)


def code_form(store, guard):
    name = st.session_state["pending_2fa"]
    st.info("کد ۶ رقمی برنامه احراز هویت (مانند Google Authenticator) را وارد کنید.")
    with st.form("code"):
        code = st.text_input("کد یک‌بارمصرف", max_chars=7)
        submitted = st.form_submit_button("تأیید", type="primary")
    if st.button("بازگشت"):
        del st.session_state["pending_2fa"]
        st.rerun()
    if not submitted:
        return

    if guard.is_locked(name):
        del st.session_state["pending_2fa"]
        st.error(f"به دلیل تلاش‌های ناموفق، ورود به این حساب تا {guard.seconds_left(name)} ثانیه دیگر ممکن نیست.")
        return
    if store.check_totp(name, code):
        finish_login(store, guard, name)
    guard.record_failure(name)
    st.error("کد وارد شده اشتباه یا منقضی است.")


def signup_form(store, guard, customer_ids, customer_title):
    with st.form("signup"):
        username = st.text_input("نام کاربری", help="حروف کوچک انگلیسی، عدد، نقطه و _")
        password = st.text_input("رمز عبور", type="password",
                                 help="حداقل ۸ کاراکتر، شامل حرف انگلیسی و عدد")
        password2 = st.text_input("تکرار رمز عبور", type="password")
        customer = st.selectbox("حساب بانکی", customer_ids, format_func=customer_title)
        st.caption("در این نسخه نمایشی، به جای احراز هویت مشتری در شعبه، "
                   "یکی از حساب‌های نمونه به کاربر اختصاص داده می‌شود.")
        submitted = st.form_submit_button("ثبت‌نام", type="primary")
    if not submitted:
        return

    problems = store.check_new_user(username, password, password2)
    if problems:
        for p in problems:
            st.error(p)
        return
    name = normalize(username)
    store.create(name, password, customer)
    finish_login(store, guard, name)


def login_page(store, guard, customer_ids, customer_title, demo_password):
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.title("سامانه مدیریت مالی شخصی")
        if "notice" in st.session_state:
            st.warning(st.session_state.pop("notice"))

        if "pending_2fa" in st.session_state:
            code_form(store, guard)
            return

        login_tab, signup_tab = st.tabs(["ورود", "ثبت‌نام"])
        with login_tab:
            login_form(store, guard)
            with st.expander("حساب نمایشی"):
                st.markdown(f"نام کاربری: `demo`  \nرمز عبور: `{demo_password}`")
                st.caption("برای دیدن ورود دومرحله‌ای، یک حساب جدید بسازید.")
        with signup_tab:
            signup_form(store, guard, customer_ids, customer_title)


def setup_2fa_page(store, name):
    """Shown after sign-up: the account can't be used until 2FA is on."""
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.title("فعال‌سازی ورود دومرحله‌ای")
        st.markdown(
            "۱. برنامه‌ای مانند **Google Authenticator** یا **Microsoft Authenticator** را روی گوشی نصب کنید.  \n"
            "۲. کد QR زیر را با آن اسکن کنید.  \n"
            "۳. کد ۶ رقمی که برنامه نشان می‌دهد را وارد کنید."
        )
        secret = st.session_state.setdefault("new_totp_secret", security.new_totp_secret())
        st.image(qr_png(security.totp_uri(secret, name)), width=220)
        with st.expander("اسکن ممکن نیست؟"):
            st.caption("این کلید را دستی در برنامه وارد کنید:")
            st.code(secret)

        with st.form("enable_2fa"):
            code = st.text_input("کد ۶ رقمی", max_chars=7)
            submitted = st.form_submit_button("فعال‌سازی", type="primary")
        if submitted:
            if security.verify_totp(secret, code):
                store.set_totp(name, secret)
                del st.session_state["new_totp_secret"]
                st.session_state["page"] = "مدیریت رضایت"
                st.rerun()
            st.error("کد درست نیست. ساعت گوشی را بررسی کنید و کد جدید را وارد کنید.")
