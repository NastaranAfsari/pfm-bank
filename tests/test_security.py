import time

import pyotp
import pytest
from cryptography.fernet import Fernet

from pfm import security


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    # use a throwaway key so tests never touch the real one
    monkeypatch.setenv("PFM_SECRET_KEY", Fernet.generate_key().decode())


# passwords

def test_policy_accepts_good_password():
    assert security.check_password_policy("Bank2026pass") == []


@pytest.mark.parametrize("pw", ["short1", "onlyletters", "12345678"])
def test_policy_rejects_weak_passwords(pw):
    assert security.check_password_policy(pw)


def test_policy_rejects_too_long():
    assert security.check_password_policy("a1" * 40)


def test_hash_and_verify():
    h = security.hash_password("Bank2026pass")
    assert h != "Bank2026pass"
    assert h.startswith("$2b$12$")
    assert security.verify_password("Bank2026pass", h)
    assert not security.verify_password("bank2026pass", h)


def test_same_password_gets_different_salt():
    assert security.hash_password("Bank2026pass") != security.hash_password("Bank2026pass")


def test_persian_password():
    h = security.hash_password("رمز۱۲۳abc")
    assert security.verify_password("رمز۱۲۳abc", h)


def test_verify_with_broken_hash():
    assert not security.verify_password("Bank2026pass", "not-a-hash")


def test_hash_rejects_more_than_72_bytes():
    with pytest.raises(ValueError):
        security.hash_password("x" * 73)


# encryption

def test_encrypt_roundtrip():
    token = security.encrypt_field("حقوق ماهانه: 20000")
    assert "20000" not in token
    assert security.decrypt_field(token) == "حقوق ماهانه: 20000"


def test_encrypt_is_randomized():
    assert security.encrypt_field("same") != security.encrypt_field("same")


def test_tampered_token_is_rejected():
    token = security.encrypt_field("secret")
    bad = token[:-5] + ("A" if token[-5] != "A" else "B") + token[-4:]
    with pytest.raises(ValueError):
        security.decrypt_field(bad)


def test_wrong_key_is_rejected(monkeypatch):
    token = security.encrypt_field("secret")
    monkeypatch.setenv("PFM_SECRET_KEY", Fernet.generate_key().decode())
    with pytest.raises(ValueError):
        security.decrypt_field(token)


def test_none_passes_through():
    assert security.encrypt_field(None) is None
    assert security.decrypt_field(None) is None


# TOTP

def test_totp_current_code():
    secret = security.new_totp_secret()
    assert security.verify_totp(secret, pyotp.TOTP(secret).now())


def test_totp_code_with_spaces():
    secret = security.new_totp_secret()
    code = pyotp.TOTP(secret).now()
    assert security.verify_totp(secret, code[:3] + " " + code[3:])


def _valid_codes(secret):
    totp = pyotp.TOTP(secret)
    now = time.time()
    return {totp.at(now + k * 30) for k in (-1, 0, 1)}


def test_totp_wrong_and_malformed_codes():
    secret = security.new_totp_secret()
    valid = _valid_codes(secret)
    wrong = next(f"{n:06d}" for n in range(1_000_000) if f"{n:06d}" not in valid)
    assert not security.verify_totp(secret, wrong)
    assert not security.verify_totp(secret, "abc123")
    assert not security.verify_totp(secret, "12345")


def test_totp_expired_code():
    secret = security.new_totp_secret()
    old = pyotp.TOTP(secret).at(time.time() - 600)
    if old in _valid_codes(secret):  # one-in-a-million coincidence
        pytest.skip("old code happens to equal a current one")
    assert not security.verify_totp(secret, old)


def test_totp_uri():
    uri = security.totp_uri(security.new_totp_secret(), "ali")
    assert uri.startswith("otpauth://totp/")
    assert "issuer=PFM%20Bank" in uri


# masking

def test_mask_card():
    assert security.mask_card("6037-9912-3456-7890") == "603799******7890"
    assert security.mask_card("1234") == "****"


# login guard

def test_login_guard_locks_and_unlocks():
    now = [1000.0]
    guard = security.LoginGuard(max_attempts=3, lock_seconds=60, clock=lambda: now[0])
    for _ in range(2):
        guard.record_failure("ali")
    assert not guard.is_locked("ali")
    guard.record_failure("ali")
    assert guard.is_locked("ali")
    assert guard.seconds_left("ali") == 60
    now[0] += 61
    assert not guard.is_locked("ali")


def test_login_guard_success_resets_counter():
    guard = security.LoginGuard(max_attempts=3)
    guard.record_failure("ali")
    guard.record_failure("ali")
    guard.record_success("ali")
    guard.record_failure("ali")
    assert not guard.is_locked("ali")
