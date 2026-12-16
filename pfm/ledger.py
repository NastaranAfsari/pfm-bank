"""
Consent ledger: every grant / revoke of a customer's consent is stored as a block.
Each block keeps the hash of the previous block, so changing any old record
breaks the chain and verify() detects it.

The customer id is never written in the ledger itself; we store an HMAC of it
(pseudonymous subject), so the chain can be shared with an auditor without
exposing who the customers are.
"""
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from pfm.security import load_key

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "data" / "consent_ledger.json"

ACTIONS = ("grant", "revoke")
SCOPES = {
    "analytics": "تحلیل تراکنش‌ها و نمایش بینش مالی",
    "forecast": "پیش‌بینی جریان نقد و پیشنهاد بودجه",
    "offers": "دریافت پیشنهاد محصولات بانکی",
}
GENESIS_HASH = "0" * 64


def subject_id(customer_id):
    key = load_key()
    return hmac.new(key, customer_id.encode("utf-8"), hashlib.sha256).hexdigest()


def block_hash(block):
    body = {k: block[k] for k in ("index", "timestamp", "subject", "action", "scope", "prev_hash")}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ConsentLedger:
    def __init__(self, path=None, clock=_now):
        # path=None keeps everything in memory (used in tests)
        self.path = Path(path) if path else None
        self.clock = clock
        self.chain = []
        if self.path and self.path.exists():
            self.chain = json.loads(self.path.read_text(encoding="utf-8"))
        if not self.chain:
            self.chain = [self._genesis()]
            self._save()

    def _genesis(self):
        block = {"index": 0, "timestamp": self.clock(), "subject": "", "action": "genesis",
                 "scope": "", "prev_hash": GENESIS_HASH}
        block["hash"] = block_hash(block)
        return block

    def _save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.chain, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)  # atomic on windows and linux

    def add(self, customer_id, action, scope):
        if action not in ACTIONS:
            raise ValueError(f"unknown action: {action}")
        if scope not in SCOPES:
            raise ValueError(f"unknown scope: {scope}")
        prev = self.chain[-1]
        block = {
            "index": prev["index"] + 1,
            "timestamp": self.clock(),
            "subject": subject_id(customer_id),
            "action": action,
            "scope": scope,
            "prev_hash": prev["hash"],
        }
        block["hash"] = block_hash(block)
        self.chain.append(block)
        self._save()
        return block

    def find_tampered(self):
        """Index of the first broken block, or None if the chain is intact."""
        for i, block in enumerate(self.chain):
            if block_hash(block) != block["hash"]:
                return i
            expected_prev = GENESIS_HASH if i == 0 else self.chain[i - 1]["hash"]
            if block["prev_hash"] != expected_prev or block["index"] != i:
                return i
        return None

    def verify(self):
        return self.find_tampered() is None

    def history(self, customer_id):
        sid = subject_id(customer_id)
        return [b for b in self.chain if b["subject"] == sid]

    def current_consents(self, customer_id):
        state = {scope: False for scope in SCOPES}
        for block in self.history(customer_id):
            state[block["scope"]] = block["action"] == "grant"
        return state

    def has_consent(self, customer_id, scope):
        return self.current_consents(customer_id).get(scope, False)
