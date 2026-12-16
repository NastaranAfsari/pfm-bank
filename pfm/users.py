"""
User accounts of the web app, saved in data/users.json.

- passwords are stored only as bcrypt hashes
- the TOTP secret, the linked customer id and the user's own inputs
  (income, goal, ...) are encrypted with Fernet before saving
"""
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from pfm import security

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "data" / "users.json"

USERNAME_RE = re.compile(r"[a-z0-9_.]{3,30}")
INPUT_KEYS = ("verified_monthly_income_minor", "goal_amount_minor",
              "goal_months", "total_emergency_fund_minor")

# used when the username does not exist, so a wrong username takes
# as long as a wrong password (no hint about which usernames exist)
_DUMMY_HASH = security.hash_password("dummy-password-1")


def normalize(username):
    return username.strip().lower()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserStore:
    def __init__(self, path=None):
        # path=None keeps everything in memory (used in tests)
        self.path = Path(path) if path else None
        self.users = {}
        self._lock = threading.Lock()
        if self.path and self.path.exists():
            self.users = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.users, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def exists(self, username):
        return normalize(username) in self.users

    def check_new_user(self, username, password, password2):
        """Returns a list of problems for the sign-up form."""
        problems = []
        name = normalize(username)
        if not USERNAME_RE.fullmatch(name):
            problems.append("نام کاربری باید ۳ تا ۳۰ کاراکتر و فقط شامل حروف انگلیسی، عدد، نقطه و _ باشد.")
        elif name in self.users:
            problems.append("این نام کاربری قبلاً ثبت شده است.")
        problems += security.check_password_policy(password)
        if password != password2:
            problems.append("تکرار رمز عبور با خود رمز یکسان نیست.")
        return problems

    def create(self, username, password, customer_id, totp_secret=None, demo=False):
        name = normalize(username)
        if not USERNAME_RE.fullmatch(name):
            raise ValueError("invalid username")
        if security.check_password_policy(password):
            raise ValueError("weak password")
        with self._lock:
            if name in self.users:
                raise ValueError("username already exists")
            self.users[name] = {
                "password_hash": security.hash_password(password),
                "customer": security.encrypt_field(customer_id),
                "totp": security.encrypt_field(totp_secret),
                "inputs": None,
                "demo": demo,
                "created_at": _now(),
                "last_login": None,
            }
            self._save()

    def authenticate(self, username, password):
        user = self.users.get(normalize(username))
        if user is None:
            security.verify_password(password, _DUMMY_HASH)
            return False
        return security.verify_password(password, user["password_hash"])

    def mark_login(self, username):
        """Saves the login time and returns the previous one."""
        with self._lock:
            user = self.users[normalize(username)]
            previous = user["last_login"]
            user["last_login"] = _now()
            self._save()
        return previous

    def is_demo(self, username):
        return self.users[normalize(username)]["demo"]

    def customer_id(self, username):
        return security.decrypt_field(self.users[normalize(username)]["customer"])

    # ---------- two-factor ----------

    def has_2fa(self, username):
        return self.users[normalize(username)]["totp"] is not None

    def set_totp(self, username, secret):
        with self._lock:
            self.users[normalize(username)]["totp"] = security.encrypt_field(secret)
            self._save()

    def check_totp(self, username, code):
        token = self.users[normalize(username)]["totp"]
        if token is None:
            return False
        return security.verify_totp(security.decrypt_field(token), code)

    # ---------- password ----------

    def change_password(self, username, old_password, new_password):
        if not self.authenticate(username, old_password):
            raise ValueError("رمز عبور فعلی اشتباه است.")
        problems = security.check_password_policy(new_password)
        if problems:
            raise ValueError(problems[0])
        with self._lock:
            self.users[normalize(username)]["password_hash"] = security.hash_password(new_password)
            self._save()

    # ---------- user inputs (income, goal, emergency fund) ----------

    def get_inputs(self, username):
        token = self.users[normalize(username)]["inputs"]
        saved = json.loads(security.decrypt_field(token)) if token else {}
        # a value that was never entered stays None (unknown), never 0
        return {k: saved.get(k) for k in INPUT_KEYS}

    def save_inputs(self, username, inputs):
        clean = {k: inputs.get(k) for k in INPUT_KEYS}
        with self._lock:
            self.users[normalize(username)]["inputs"] = security.encrypt_field(json.dumps(clean))
            self._save()
