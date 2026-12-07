"""The persistent vault: encrypted at rest, bound to its request id, owner-only, expiring, fail-closed."""

from __future__ import annotations

import os
import stat

import pytest
from cryptography.exceptions import InvalidTag

from privacy_gateway.engine.vault import SqliteVault, Vault, VaultConfigError, open_vault

KEY = bytes(range(32))
MAP = {"[PAN_1]": "AKRPK4821M", "[NAME_1]": "Rajesh Kumar", "[AADHAAR_1]": "3588 1399 8697"}


def _all_bytes(path) -> bytes:
    data = b""
    for suffix in ("", "-wal", "-shm"):
        p = f"{path}{suffix}"
        if os.path.exists(p):
            data += open(p, "rb").read()
    return data


def test_round_trip_and_survives_restart(tmp_path):
    db = tmp_path / "vault.db"
    v = SqliteVault(db, KEY)
    rid = v.put(MAP)
    assert v.get(rid) == MAP
    v.close()
    again = SqliteVault(db, KEY)
    assert again.get(rid) == MAP
    assert len(again) == 1


def test_no_plaintext_on_disk(tmp_path):
    db = tmp_path / "vault.db"
    v = SqliteVault(db, KEY)
    v.put(MAP)
    raw = _all_bytes(db)
    for value in MAP.values():
        assert value.encode() not in raw
    assert b"[PAN_1]" not in raw  # even the placeholder labels are inside the ciphertext


@pytest.mark.skipif(
    os.name == "nt", reason="Windows ignores POSIX file modes; owner-only is not enforced there (docs/security.md T4)"
)
def test_file_is_owner_only(tmp_path):
    db = tmp_path / "vault.db"
    SqliteVault(db, KEY)
    assert stat.S_IMODE(os.stat(db).st_mode) == 0o600


def test_wrong_key_cannot_read(tmp_path):
    db = tmp_path / "vault.db"
    rid = SqliteVault(db, KEY).put(MAP)
    other = SqliteVault(db, bytes(32))
    with pytest.raises(InvalidTag):
        other.get(rid)


def test_row_is_bound_to_its_request_id(tmp_path):
    db = tmp_path / "vault.db"
    v = SqliteVault(db, KEY)
    rid = v.put(MAP)
    nonce, blob = v._db.execute("SELECT nonce, blob FROM vault WHERE request_id = ?", (rid,)).fetchone()
    v._db.execute("INSERT INTO vault VALUES ('stolen-id', 9e12, ?, ?)", (nonce, blob))
    with pytest.raises(InvalidTag):
        v.get("stolen-id")


def test_rows_expire(tmp_path):
    v = SqliteVault(tmp_path / "vault.db", KEY, ttl=-1)
    rid = v.put(MAP)
    assert v.get(rid) is None
    assert len(v) == 0


def test_open_vault_fails_closed_without_key(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_PATH", str(tmp_path / "vault.db"))
    monkeypatch.delenv("VAULT_KEY", raising=False)
    with pytest.raises(VaultConfigError):
        open_vault()
    monkeypatch.setenv("VAULT_KEY", "abcd")  # too short
    with pytest.raises(VaultConfigError):
        open_vault()
    monkeypatch.setenv("VAULT_KEY", KEY.hex())
    assert isinstance(open_vault(), SqliteVault)
    monkeypatch.delenv("VAULT_PATH")
    assert isinstance(open_vault(), Vault)
