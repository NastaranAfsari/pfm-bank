import json

import pyotp
import pytest
from cryptography.fernet import Fernet

from pfm import security
from pfm.users import UserStore

PASSWORD = "Bank2026pass"


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    monkeypatch.setenv("PFM_SECRET_KEY", Fernet.generate_key().decode())


@pytest.fixture
def store():
    s = UserStore()
    s.create("Sara", PASSWORD, "BK_C3745")
    return s


def test_login(store):
    assert store.authenticate("sara", PASSWORD)
    assert store.authenticate("  SARA ", PASSWORD)  # usernames are case-insensitive
    assert not store.authenticate("sara", "Wrong2026pass")
    assert not store.authenticate("nobody", PASSWORD)


def test_password_is_not_stored(store):
    user = store.users["sara"]
    assert PASSWORD not in json.dumps(user)
    assert user["password_hash"].startswith("$2b$12$")


def test_customer_id_is_encrypted(store):
    assert "BK_C3745" not in json.dumps(store.users)
    assert store.customer_id("sara") == "BK_C3745"


def test_duplicate_username(store):
    with pytest.raises(ValueError):
        store.create("SARA", PASSWORD, "BK_C1068")


@pytest.mark.parametrize("name", ["ab", "with space", "علی", "a" * 31])
def test_bad_usernames(name):
    problems = UserStore().check_new_user(name, PASSWORD, PASSWORD)
    assert problems


def test_sign_up_form_checks(store):
    assert UserStore().check_new_user("new.user_1", PASSWORD, PASSWORD) == []
    assert store.check_new_user("sara", PASSWORD, PASSWORD)  # already taken
    assert UserStore().check_new_user("ali", "weak", "weak")
    assert UserStore().check_new_user("ali", PASSWORD, PASSWORD + "x")


def test_two_factor(store):
    assert not store.has_2fa("sara")
    assert not store.check_totp("sara", "123456")

    secret = security.new_totp_secret()
    store.set_totp("sara", secret)
    assert store.has_2fa("sara")
    assert secret not in json.dumps(store.users)
    assert store.check_totp("sara", pyotp.TOTP(secret).now())
    assert not store.check_totp("sara", "abcdef")


def test_change_password(store):
    with pytest.raises(ValueError):
        store.change_password("sara", "Wrong2026pass", "Other2026pass")
    with pytest.raises(ValueError):
        store.change_password("sara", PASSWORD, "weak")
    store.change_password("sara", PASSWORD, "Other2026pass")
    assert store.authenticate("sara", "Other2026pass")
    assert not store.authenticate("sara", PASSWORD)


def test_inputs_start_unknown(store):
    assert store.get_inputs("sara") == {
        "verified_monthly_income_minor": None,
        "goal_amount_minor": None,
        "goal_months": None,
        "total_emergency_fund_minor": None,
    }


def test_inputs_are_encrypted(store):
    store.save_inputs("sara", {"verified_monthly_income_minor": 2_000_000, "goal_months": 12})
    assert "2000000" not in json.dumps(store.users)
    inputs = store.get_inputs("sara")
    assert inputs["verified_monthly_income_minor"] == 2_000_000
    assert inputs["goal_months"] == 12
    assert inputs["goal_amount_minor"] is None


def test_last_login(store):
    assert store.mark_login("sara") is None
    first = store.users["sara"]["last_login"]
    assert store.mark_login("sara") == first


def test_saved_to_file(tmp_path):
    path = tmp_path / "users.json"
    s = UserStore(path)
    s.create("sara", PASSWORD, "BK_C3745", demo=True)
    s.save_inputs("sara", {"goal_months": 6})

    again = UserStore(path)
    assert again.authenticate("sara", PASSWORD)
    assert again.is_demo("sara")
    assert again.customer_id("sara") == "BK_C3745"
    assert again.get_inputs("sara")["goal_months"] == 6
