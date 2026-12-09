"""The vault's limits and settings: bounded size, cheap expiry, key checks, PG_ names first."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from privacy_gateway.engine import vault as vault_mod
from privacy_gateway.engine.vault import SqliteVault, Vault, VaultConfigError, VaultFull, open_vault

KEY = bytes(range(32))
OTHER_KEY = bytes(range(32, 64))
MAP = {"[NAME_1]": "Asha Verma", "[PAN_1]": "AKRPK4821M"}

_VARS = (
    "PG_VAULT_PATH",
    "PG_VAULT_KEY",
    "PG_VAULT_KEY_FILE",
    "PG_VAULT_TTL_SECONDS",
    "PG_VAULT_MAX_ENTRIES",
    "VAULT_PATH",
    "VAULT_KEY",
    "VAULT_TTL_SECONDS",
    "VAULT_MAX_ENTRIES",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _VARS:
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------- speed and size
def test_twenty_thousand_puts_are_fast() -> None:
    v = Vault()
    started = time.perf_counter()
    for _ in range(20_000):
        v.put(MAP)
    assert time.perf_counter() - started < 5.0
    assert len(v) == 20_000


def test_put_then_delete_does_not_grow_the_expiry_index() -> None:
    v = Vault()
    for _ in range(10_000):
        v.delete(v.put(MAP))
    assert len(v) == 0
    assert len(v._expiry) <= 2048  # stale entries are dropped, not kept for the whole TTL


def test_a_put_beyond_max_entries_fails_closed() -> None:
    v = Vault(max_entries=3)
    ids = [v.put(MAP) for _ in range(3)]
    with pytest.raises(VaultFull):
        v.put(MAP)
    assert len(v) == 3
    assert v.put({"[NAME_1]": "Rohit Nair"}, ids[0]) == ids[0]  # replacing an existing map is not a new entry
    assert v.get(ids[0]) == {"[NAME_1]": "Rohit Nair"}
    v.delete(ids[1])
    v.put(MAP)  # a freed slot can be used again
    assert issubclass(VaultFull, RuntimeError)


def test_expired_maps_do_not_count_against_the_cap() -> None:
    v = Vault(ttl=-1, max_entries=2)
    for _ in range(10):
        v.put(MAP)
    assert len(v) == 0


def test_sqlite_vault_is_capped_too(tmp_path: Path) -> None:
    v = SqliteVault(tmp_path / "vault.db", KEY, max_entries=2)
    first = v.put(MAP)
    v.put(MAP)
    with pytest.raises(VaultFull):
        v.put(MAP)
    v.put(MAP, first)
    v.delete(first)
    v.put(MAP)
    assert len(v) == 2
    v.close()
    expired = SqliteVault(tmp_path / "expired.db", KEY, ttl=-1, max_entries=2)
    for _ in range(5):
        expired.put(MAP)  # expired rows are purged before the vault is called full
    expired.close()


def test_max_entries_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Vault().max_entries == 100_000
    monkeypatch.setenv("VAULT_MAX_ENTRIES", "7")
    assert Vault().max_entries == 7
    monkeypatch.setenv("PG_VAULT_MAX_ENTRIES", "5")
    assert Vault().max_entries == 5
    assert open_vault(max_entries=2).max_entries == 2
    monkeypatch.setenv("PG_VAULT_MAX_ENTRIES", "many")
    with pytest.raises(VaultConfigError, match="PG_VAULT_MAX_ENTRIES"):
        Vault()
    monkeypatch.setenv("PG_VAULT_MAX_ENTRIES", "0")
    with pytest.raises(VaultConfigError):
        Vault()
    with pytest.raises(VaultConfigError):
        Vault(max_entries=0)


# ---------------------------------------------------------------- expiry
def test_expired_entries_are_gone_on_get() -> None:
    v = Vault(ttl=3600)
    rid = v.put(MAP)
    assert v.get(rid) == MAP
    expired = Vault(ttl=-1)
    gone = expired.put(MAP)
    assert expired.get(gone) is None
    assert len(expired) == 0


def test_an_entry_expires_when_its_time_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1_000_000.0]
    monkeypatch.setattr(vault_mod.time, "time", lambda: now[0])
    v = Vault(ttl=60)
    old = v.put(MAP)
    other = v.put(MAP)
    now[0] += 30
    kept = v.put(MAP, old)  # replaced: its clock starts again
    now[0] += 45
    assert v.get(other) is None  # 75 s old
    assert v.get(kept) == MAP  # 45 s since it was replaced
    now[0] += 30
    assert v.get(kept) is None
    assert len(v) == 0 and v._store == {}


def test_sqlite_expiry_is_checked_on_get_between_purges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [2_000_000.0]
    monkeypatch.setattr(vault_mod.time, "time", lambda: now[0])
    v = SqliteVault(tmp_path / "vault.db", KEY, ttl=10)
    rid = v.put(MAP)
    assert v.get(rid) == MAP
    now[0] += 10.5
    v._next_purge = now[0] + 100  # hold the purge back: the read alone must refuse the expired row
    assert v.get(rid) is None
    assert len(v) == 0
    v.close()


def test_default_ttl_is_a_day_and_the_environment_can_change_it(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Vault()._ttl == 24 * 3600
    monkeypatch.setenv("VAULT_TTL_SECONDS", "120")
    assert Vault()._ttl == 120
    monkeypatch.setenv("PG_VAULT_TTL_SECONDS", "30")
    assert Vault()._ttl == 30
    assert open_vault(ttl=5)._ttl == 5
    monkeypatch.setenv("PG_VAULT_TTL_SECONDS", "soon")
    with pytest.raises(VaultConfigError, match="PG_VAULT_TTL_SECONDS"):
        Vault()


# ---------------------------------------------------------------- keys
def test_a_bad_key_in_the_environment_is_a_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VAULT_KEY", "zz")
    with pytest.raises(VaultConfigError) as e:
        Vault()
    assert "zz" not in str(e.value) and "VAULT_KEY" in str(e.value)
    monkeypatch.setenv("VAULT_KEY", "abcd")  # hex, but not 256 bits
    with pytest.raises(VaultConfigError):
        Vault()
    with pytest.raises(VaultConfigError):
        Vault(key=b"short")


def test_the_in_memory_vault_uses_the_environment_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VAULT_KEY", KEY.hex())
    a, b = Vault(), Vault()
    rid = a.put(MAP)
    b._store[rid] = a._store[rid]
    assert b.get(rid) == MAP  # same key: one vault can read the other's blob


def test_pg_names_win_over_the_legacy_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    legacy, current = tmp_path / "legacy.db", tmp_path / "current.db"
    monkeypatch.setenv("VAULT_PATH", str(legacy))
    monkeypatch.setenv("VAULT_KEY", OTHER_KEY.hex())
    monkeypatch.setenv("PG_VAULT_PATH", str(current))
    monkeypatch.setenv("PG_VAULT_KEY", KEY.hex())
    v = open_vault()
    assert isinstance(v, SqliteVault)
    rid = v.put(MAP)
    v.close()
    assert current.exists() and not legacy.exists()
    reader = SqliteVault(current, KEY)  # written under PG_VAULT_KEY, not VAULT_KEY
    assert reader.get(rid) == MAP
    reader.close()


def test_legacy_names_still_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VAULT_PATH", str(tmp_path / "vault.db"))
    with pytest.raises(VaultConfigError, match="VAULT_PATH"):
        open_vault()
    monkeypatch.setenv("VAULT_KEY", KEY.hex())
    v = open_vault()
    assert isinstance(v, SqliteVault) and v.persistent
    v.close()
    monkeypatch.delenv("VAULT_PATH")
    assert isinstance(open_vault(), Vault) and not open_vault().persistent


def test_the_key_file_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = tmp_path / "vault.key"
    key_file.write_text(KEY.hex() + "\n", encoding="utf-8")
    monkeypatch.setenv("PG_VAULT_PATH", str(tmp_path / "vault.db"))
    monkeypatch.setenv("PG_VAULT_KEY_FILE", str(key_file))
    v = open_vault()
    rid = v.put(MAP)
    assert isinstance(v, SqliteVault)
    v.close()
    reader = SqliteVault(tmp_path / "vault.db", KEY)
    assert reader.get(rid) == MAP
    reader.close()

    key_file.write_text("not a key", encoding="utf-8")
    with pytest.raises(VaultConfigError) as e:
        open_vault()
    assert "PG_VAULT_KEY_FILE" in str(e.value) and "not a key" not in str(e.value)
    monkeypatch.setenv("PG_VAULT_KEY_FILE", str(tmp_path / "missing.key"))
    with pytest.raises(VaultConfigError, match="PG_VAULT_KEY_FILE"):
        open_vault()
    monkeypatch.setenv("PG_VAULT_KEY", KEY.hex())  # the variable wins over the file
    open_vault().close()  # type: ignore[union-attr]


# ---------------------------------------------------------------- threads
def test_len_is_correct_under_eight_threads() -> None:
    v = Vault()
    per_thread, threads_n = 500, 8
    lengths: list[int] = []
    errors: list[BaseException] = []
    start = threading.Barrier(threads_n)

    def work() -> None:
        try:
            start.wait()
            mine = []
            for i in range(per_thread):
                mine.append(v.put(MAP))
                if i % 50 == 0:
                    lengths.append(len(v))
            for rid in mine[::2]:
                v.delete(rid)
        except BaseException as e:  # noqa: BLE001 - reported below
            errors.append(e)

    threads = [threading.Thread(target=work) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(v) == threads_n * per_thread // 2
    assert all(0 < n <= threads_n * per_thread for n in lengths)


def test_the_cap_holds_under_threads() -> None:
    v = Vault(max_entries=100)
    full = []

    def work() -> None:
        for _ in range(100):
            try:
                v.put(MAP)
            except VaultFull:
                full.append(1)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(v) == 100 and len(full) == 700
