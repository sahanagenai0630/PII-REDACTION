"""Token vault: placeholder -> original value, per request, AES-256-GCM encrypted, with a TTL.

Two stores with the same interface (put / get / delete / len):

- `Vault`: in memory. Used by tests and when no vault path is set. Lost on restart.
- `SqliteVault`: a local SQLite file. Survives restarts. Every row is the whole placeholder map of
  one request, encrypted with AES-256-GCM under the vault key; the request id is the associated
  data, so a row copied under another id does not decrypt. Plaintext is never written to disk and
  rows expire after the TTL (24 h by default).

  File permissions: on POSIX the file is created owner-only (0600). On Windows POSIX modes are
  ignored, so the file is protected only by the permissions of the folder it is in; keep it in a
  folder that only the service account can read. The Windows behaviour is untested.

Both stores are bounded. A vault holds at most `max_entries` live maps; when it is full, `put`
raises `VaultFull` and the request fails closed, because a request whose map cannot be stored could
never be restored. Expired maps are dropped first, so a vault is only full of maps that are still
within their TTL. Call `delete` (Gateway.forget) when a request is finished to free its slot early.

Settings, read from the environment. The PG_ name wins over the older name:

    PG_VAULT_PATH / VAULT_PATH                  the SQLite file; without it the vault is in memory
    PG_VAULT_KEY / VAULT_KEY                    the key, 64 hex characters (256 bits)
    PG_VAULT_KEY_FILE                           a file holding the hex key (a mounted secret); read once
    PG_VAULT_TTL_SECONDS / VAULT_TTL_SECONDS    how long a map is kept, default 86400
    PG_VAULT_MAX_ENTRIES / VAULT_MAX_ENTRIES    the cap on live maps, default 100000

`open_vault()` picks the store from the environment and fails closed: a path without a key is
refused, because a random key would make the stored maps unreadable after a restart. A key that is
not 64 hex characters is refused with `VaultConfigError`, for the in-memory vault too.
Production would put the key in a KMS and the rows in a shared database.
Reversible placeholders are still personal data under GDPR and the DPDP Act.
"""

from __future__ import annotations

import hashlib
import heapq
import hmac
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from privacy_gateway.errors import PrivacyGatewayError

DEFAULT_TTL_SECONDS = 24 * 3600
DEFAULT_MAX_ENTRIES = 100_000


class VaultConfigError(RuntimeError, PrivacyGatewayError):
    """The vault cannot start safely (for example a persistent path without a key)."""


class VaultFull(RuntimeError, PrivacyGatewayError):
    """The vault already holds `max_entries` live placeholder maps, so this one was not stored.

    The request must not go on: without a stored map its reply could never be restored. Free slots
    with `delete` (Gateway.forget), wait for maps to expire, or raise the cap.
    """


def _first_env(*names: str) -> tuple[str, str] | None:
    """The first of these variables that is set and not blank, as (name, value)."""
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return name, value
    return None


def _int_env(names: tuple[str, ...], default: int, *, minimum: int | None = None) -> int:
    found = _first_env(*names)
    if found is None:
        return default
    name, raw = found
    try:
        value = int(raw)
    except ValueError:
        raise VaultConfigError(f"{name} must be a whole number") from None
    if minimum is not None and value < minimum:
        raise VaultConfigError(f"{name} must be {minimum} or more")
    return value


_TTL_ENV = ("PG_VAULT_TTL_SECONDS", "VAULT_TTL_SECONDS")
_MAX_ENV = ("PG_VAULT_MAX_ENTRIES", "VAULT_MAX_ENTRIES")


def default_ttl() -> int:
    """The TTL from the environment, else 24 hours."""
    return _int_env(_TTL_ENV, DEFAULT_TTL_SECONDS, minimum=1)


def default_max_entries() -> int:
    """The cap on live maps from the environment, else 100,000."""
    return _int_env(_MAX_ENV, DEFAULT_MAX_ENTRIES, minimum=1)


def _ttl_at_import() -> int:
    try:
        return default_ttl()
    except VaultConfigError:
        return DEFAULT_TTL_SECONDS  # importing must not fail; opening a vault reports the bad value


TTL_SECONDS = _ttl_at_import()
"""The TTL as it was when this module was imported. Kept for older code; vaults read it when opened."""


def _key_from_hex(value: str, source: str = "the vault key") -> bytes:
    """Decode a hex key. `source` names where it came from in the error; the value is never shown."""
    try:
        key = bytes.fromhex(value.strip())
    except ValueError:
        raise VaultConfigError(f"{source} must be 64 hex characters") from None
    if len(key) != 32:
        raise VaultConfigError(f"{source} must be 64 hex characters (256 bits)")
    return key


def _key_from_env() -> bytes | None:
    """The key from PG_VAULT_KEY, then PG_VAULT_KEY_FILE, then VAULT_KEY. None when none is set."""
    found = _first_env("PG_VAULT_KEY")
    if found is not None:
        return _key_from_hex(found[1], found[0])
    key_file = _first_env("PG_VAULT_KEY_FILE")
    if key_file is not None:
        try:
            text = Path(key_file[1]).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise VaultConfigError(f"PG_VAULT_KEY_FILE could not be read ({type(e).__name__})") from None
        return _key_from_hex(text, "the key in PG_VAULT_KEY_FILE")
    found = _first_env("VAULT_KEY")
    if found is not None:
        return _key_from_hex(found[1], found[0])
    return None


def _check_limits(ttl: int | None, max_entries: int | None) -> tuple[int, int]:
    ttl = default_ttl() if ttl is None else ttl
    max_entries = default_max_entries() if max_entries is None else max_entries
    if max_entries < 1:
        raise VaultConfigError("max_entries must be 1 or more")
    return ttl, max_entries


class Vault:
    """In-memory vault. Thread-safe. Every map is encrypted, so a memory dump shows no plain values."""

    persistent = False

    def __init__(self, key: bytes | None = None, ttl: int | None = None, max_entries: int | None = None):
        if key is None:
            key = _key_from_env() or AESGCM.generate_key(bit_length=256)
        elif len(key) != 32:
            raise VaultConfigError("the vault key must be 256 bits")
        self._aes = AESGCM(key)
        self._ttl, self._max = _check_limits(ttl, max_entries)
        self._store: dict[str, tuple[float, bytes, bytes]] = {}
        # (expiry, request id) for every put, soonest first: expired maps are found without scanning
        # the store. An entry is stale once its map is replaced or deleted; stale entries are skipped
        # when they surface, and the heap is rebuilt if they pile up (see _forget_stale).
        self._expiry: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    @property
    def max_entries(self) -> int:
        return self._max

    def put(self, mapping: dict[str, str], request_id: str | None = None) -> str:
        """Store a placeholder map; pass `request_id` to replace an existing request's map (human review).

        Raises `VaultFull` when the vault already holds `max_entries` live maps and this is a new one.
        """
        request_id = request_id or str(uuid.uuid4())
        nonce = os.urandom(12)
        blob = self._aes.encrypt(nonce, json.dumps(mapping, ensure_ascii=False).encode(), request_id.encode())
        with self._lock:
            now = time.time()
            self._purge(now)
            if request_id not in self._store and len(self._store) >= self._max:
                raise VaultFull(f"the vault is full ({self._max} live placeholder maps); nothing was stored")
            expires = now + self._ttl
            self._store[request_id] = (expires, nonce, blob)
            heapq.heappush(self._expiry, (expires, request_id))
            self._forget_stale()
        return request_id

    def get(self, request_id: str) -> dict[str, str] | None:
        with self._lock:
            self._purge(time.time())
            item = self._store.get(request_id)
        if item is None:
            return None
        _, nonce, blob = item
        mapping: dict[str, str] = json.loads(self._aes.decrypt(nonce, blob, request_id.encode()))
        return mapping

    def delete(self, request_id: str) -> None:
        with self._lock:
            self._store.pop(request_id, None)

    def __len__(self) -> int:
        with self._lock:
            self._purge(time.time())
            return len(self._store)

    def _purge(self, now: float) -> None:
        """Drop expired maps. Costs time only for the maps that have expired, not for the whole store."""
        heap = self._expiry
        while heap and heap[0][0] < now:
            expires, rid = heapq.heappop(heap)
            item = self._store.get(rid)
            if item is not None and item[0] == expires:  # else: replaced or deleted since this entry
                del self._store[rid]

    def _forget_stale(self) -> None:
        """Rebuild the expiry heap when most of it points at maps that were replaced or deleted.

        A service that calls put then delete for every request would otherwise grow the heap by one
        entry per request until the TTL passes. The rebuild is amortised: it runs only after the heap
        has doubled past the live maps.
        """
        if len(self._expiry) > 2 * len(self._store) + 1024:
            self._expiry = [(item[0], rid) for rid, item in self._store.items()]
            heapq.heapify(self._expiry)


class SqliteVault:
    """Persistent vault in one SQLite file. Same interface as `Vault`.

    The file is created owner-only (0600) on POSIX. On Windows the folder's permissions are what
    protect it (untested there).
    """

    persistent = True

    def __init__(self, path: str | Path, key: bytes, ttl: int | None = None, max_entries: int | None = None):
        if len(key) != 32:
            raise VaultConfigError("the vault key must be 256 bits")
        self._aes = AESGCM(key)
        # A second secret derived from the key, for callers that need stable names tied to this vault
        # (the service names the owner of a map with it). It cannot be turned back into the key.
        self._owner_secret = hmac.new(key, b"privacy-gateway/map-owner/1", hashlib.sha256).digest()
        self._ttl, self._max = _check_limits(ttl, max_entries)
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            # create owner-only before SQLite opens it (POSIX; Windows ignores the mode)
            fd = os.open(self._path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        self._lock = threading.Lock()
        self._next_purge = 0.0
        self._db = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA secure_delete=ON")  # overwrite deleted rows' pages
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS vault (request_id TEXT PRIMARY KEY, expires_at REAL NOT NULL,"
            " nonce BLOB NOT NULL, blob BLOB NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS vault_expiry ON vault (expires_at)")

    @property
    def max_entries(self) -> int:
        return self._max

    def owner_secret(self) -> bytes:
        """32 bytes derived from the vault key; the same for every process that opens this vault."""
        return self._owner_secret

    def put(self, mapping: dict[str, str], request_id: str | None = None) -> str:
        """Store a placeholder map; pass `request_id` to replace an existing request's map.

        Raises `VaultFull` when the file already holds `max_entries` live maps and this is a new one.
        """
        request_id = request_id or str(uuid.uuid4())
        nonce = os.urandom(12)
        blob = self._aes.encrypt(nonce, json.dumps(mapping, ensure_ascii=False).encode(), request_id.encode())
        with self._lock:
            now = time.time()
            self._purge(now)
            if self._count() >= self._max and not self._exists(request_id):
                self._purge(now, force=True)  # expired rows must not be what makes it full
                if self._count() >= self._max:
                    raise VaultFull(f"the vault is full ({self._max} live placeholder maps); nothing was stored")
            self._db.execute(
                "INSERT OR REPLACE INTO vault (request_id, expires_at, nonce, blob) VALUES (?, ?, ?, ?)",
                (request_id, now + self._ttl, nonce, blob),
            )
        return request_id

    def get(self, request_id: str) -> dict[str, str] | None:
        with self._lock:
            now = time.time()
            self._purge(now)
            # the expiry is checked here as well, because the purge runs at most once a second
            row = self._db.execute(
                "SELECT nonce, blob FROM vault WHERE request_id = ? AND expires_at >= ?", (request_id, now)
            ).fetchone()
        if row is None:
            return None
        mapping: dict[str, str] = json.loads(self._aes.decrypt(row[0], row[1], request_id.encode()))
        return mapping

    def delete(self, request_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM vault WHERE request_id = ?", (request_id,))

    def __len__(self) -> int:
        with self._lock:
            self._purge(time.time(), force=True)
            return self._count()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _count(self) -> int:
        return int(self._db.execute("SELECT COUNT(*) FROM vault").fetchone()[0])

    def _exists(self, request_id: str) -> bool:
        return self._db.execute("SELECT 1 FROM vault WHERE request_id = ?", (request_id,)).fetchone() is not None

    def _purge(self, now: float, *, force: bool = False) -> None:
        """Delete expired rows, at most once a second unless forced: a write on every read is wasteful."""
        if not force and now < self._next_purge:
            return
        self._next_purge = now + 1.0
        self._db.execute("DELETE FROM vault WHERE expires_at < ?", (now,))


def open_vault(ttl: int | None = None, max_entries: int | None = None) -> Vault | SqliteVault:
    """The vault the environment asks for.

    PG_VAULT_PATH (or VAULT_PATH) set: the persistent SQLite vault, which needs a key from
    PG_VAULT_KEY, PG_VAULT_KEY_FILE or VAULT_KEY. Otherwise the in-memory vault, with that key if one
    is set and a fresh random key if not. `ttl` and `max_entries` override the environment.
    """
    path = _first_env("PG_VAULT_PATH", "VAULT_PATH")
    if path is None:
        return Vault(ttl=ttl, max_entries=max_entries)
    key = _key_from_env()
    if key is None:
        raise VaultConfigError(
            f"{path[0]} is set but no vault key is (PG_VAULT_KEY, PG_VAULT_KEY_FILE or VAULT_KEY): "
            "refusing to start with a throwaway key"
        )
    return SqliteVault(path[1], key, ttl=ttl, max_entries=max_entries)
