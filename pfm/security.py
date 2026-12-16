import os
import re
import time
from pathlib import Path

import bcrypt
import pyotp
from cryptography.fernet import Fernet, InvalidToken

ROOT = Path(__file__).resolve().parents[1]
DEV_KEY_FILE = ROOT / ".streamlit" / "dev_secret.key"

BCRYPT_ROUNDS = 12
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_BYTES = 72  # bcrypt ignores anything after 72 bytes
ISSUER = "PFM Bank"


# ---------- passwords ----------

def check_password_policy(password):
    """Returns a list of problems (empty list = password is ok)."""
    problems = []
    if len(password) < MIN_PASSWORD_LEN:
        problems.append(f"رمز عبور باید حداقل {MIN_PASSWORD_LEN} کاراکتر باشد.")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        problems.append("رمز عبور بیش از حد طولانی است.")
    if not re.search(r"[A-Za-z]", password):
        problems.append("رمز عبور باید حداقل یک حرف انگلیسی داشته باشد.")
    if not re.search(r"\d", password):
        problems.append("رمز عبور باید حداقل یک عدد داشته باشد.")
    return problems


def hash_password(password):
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("password longer than 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("ascii")


def verify_password(password, hashed):
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode("ascii"))
    except ValueError:
        # malformed hash in storage
        return False


# ---------- field encryption (Fernet = AES-128-CBC + HMAC-SHA256) ----------

def _load_key():
    key = os.environ.get("PFM_SECRET_KEY")
    if key:
        return key.encode("ascii")
    # local development only: keep a key on disk (this file is in .gitignore)
    if not DEV_KEY_FILE.exists():
        DEV_KEY_FILE.parent.mkdir(exist_ok=True)
        DEV_KEY_FILE.write_bytes(Fernet.generate_key())
    return DEV_KEY_FILE.read_bytes().strip()


def encrypt_field(text):
    if text is None:
        return None
    return Fernet(_load_key()).encrypt(str(text).encode("utf-8")).decode("ascii")


def decrypt_field(token):
    if token is None:
        return None
    try:
        return Fernet(_load_key()).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        raise ValueError("encrypted value is corrupted or the key is wrong") from None


# ---------- two-factor authentication (TOTP, RFC 6238) ----------

def new_totp_secret():
    return pyotp.random_base32()


def totp_uri(secret, username):
    # this is what the QR code contains; works with Google Authenticator, Authy, ...
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=ISSUER)


def verify_totp(secret, code):
    code = re.sub(r"\s", "", str(code))
    if not re.fullmatch(r"\d{6}", code):
        return False
    # valid_window=1 accepts the previous/next 30s code (clock drift)
    return pyotp.TOTP(secret).verify(code, valid_window=1)


# ---------- masking ----------

def mask_card(card_number):
    digits = re.sub(r"\D", "", str(card_number))
    if len(digits) < 10:
        return "*" * len(digits)
    return digits[:6] + "*" * (len(digits) - 10) + digits[-4:]


# ---------- brute-force protection ----------

class LoginGuard:
    """Locks a username for a while after too many failed logins."""

    def __init__(self, max_attempts=5, lock_seconds=300, clock=time.time):
        self.max_attempts = max_attempts
        self.lock_seconds = lock_seconds
        self.clock = clock
        self._failures = {}
        self._locked_until = {}

    def is_locked(self, username):
        until = self._locked_until.get(username)
        if until is None:
            return False
        if self.clock() >= until:
            del self._locked_until[username]
            return False
        return True

    def seconds_left(self, username):
        until = self._locked_until.get(username)
        return max(0, int(until - self.clock())) if until else 0

    def record_failure(self, username):
        count = self._failures.get(username, 0) + 1
        if count >= self.max_attempts:
            self._locked_until[username] = self.clock() + self.lock_seconds
            count = 0
        self._failures[username] = count

    def record_success(self, username):
        self._failures.pop(username, None)
