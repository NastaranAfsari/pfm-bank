import json

import pytest
from cryptography.fernet import Fernet

from pfm.ledger import GENESIS_HASH, SCOPES, ConsentLedger, subject_id


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    monkeypatch.setenv("PFM_SECRET_KEY", Fernet.generate_key().decode())


@pytest.fixture
def ledger():
    return ConsentLedger()


def test_starts_with_genesis(ledger):
    assert len(ledger.chain) == 1
    assert ledger.chain[0]["action"] == "genesis"
    assert ledger.chain[0]["prev_hash"] == GENESIS_HASH
    assert ledger.verify()


def test_blocks_are_linked(ledger):
    b1 = ledger.add("BK_C1068", "grant", "analytics")
    b2 = ledger.add("BK_C1068", "grant", "forecast")
    assert b1["prev_hash"] == ledger.chain[0]["hash"]
    assert b2["prev_hash"] == b1["hash"]
    assert [b["index"] for b in ledger.chain] == [0, 1, 2]
    assert ledger.verify()


def test_customer_id_is_not_stored(ledger):
    ledger.add("BK_C1068", "grant", "analytics")
    assert "BK_C1068" not in json.dumps(ledger.chain)
    assert ledger.chain[1]["subject"] == subject_id("BK_C1068")


def test_grant_and_revoke(ledger):
    assert ledger.current_consents("BK_C1068") == {s: False for s in SCOPES}
    ledger.add("BK_C1068", "grant", "analytics")
    ledger.add("BK_C1068", "grant", "offers")
    ledger.add("BK_C1068", "revoke", "offers")
    assert ledger.has_consent("BK_C1068", "analytics")
    assert not ledger.has_consent("BK_C1068", "offers")
    assert len(ledger.history("BK_C1068")) == 3


def test_customers_are_separate(ledger):
    ledger.add("BK_C1068", "grant", "analytics")
    assert not ledger.has_consent("BK_C7576", "analytics")
    assert ledger.history("BK_C7576") == []


def test_invalid_input(ledger):
    with pytest.raises(ValueError):
        ledger.add("BK_C1068", "delete", "analytics")
    with pytest.raises(ValueError):
        ledger.add("BK_C1068", "grant", "everything")


def test_detects_changed_record(ledger):
    ledger.add("BK_C1068", "grant", "analytics")
    ledger.add("BK_C1068", "revoke", "analytics")
    ledger.chain[2]["action"] = "grant"  # someone edits history
    assert not ledger.verify()
    assert ledger.find_tampered() == 2


def test_detects_recomputed_hash(ledger):
    from pfm.ledger import block_hash
    ledger.add("BK_C1068", "grant", "analytics")
    ledger.add("BK_C1068", "grant", "forecast")
    ledger.chain[1]["scope"] = "offers"
    ledger.chain[1]["hash"] = block_hash(ledger.chain[1])  # attacker fixes this block's hash
    assert ledger.find_tampered() == 2  # but the next block still points to the old hash


def test_detects_deleted_block(ledger):
    for scope in SCOPES:
        ledger.add("BK_C1068", "grant", scope)
    del ledger.chain[2]
    assert not ledger.verify()


def test_saved_to_file_and_reloaded(tmp_path):
    path = tmp_path / "ledger.json"
    first = ConsentLedger(path)
    first.add("BK_C1068", "grant", "analytics")
    second = ConsentLedger(path)
    assert len(second.chain) == 2
    assert second.verify()
    assert second.has_consent("BK_C1068", "analytics")


def test_tampering_in_file_is_detected(tmp_path):
    path = tmp_path / "ledger.json"
    ConsentLedger(path).add("BK_C1068", "revoke", "offers")
    data = json.loads(path.read_text(encoding="utf-8"))
    data[1]["action"] = "grant"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert not ConsentLedger(path).verify()
