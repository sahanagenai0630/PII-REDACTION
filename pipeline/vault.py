"""Token vault: placeholder -> original value, per request, AES-256-GCM encrypted, with a TTL.

Two stores with the same interface (put / get / delete / len):

- `Vault`: in memory. Used by tests and when no VAULT_PATH is set. Lost on restart.
- `SqliteVault`: a local SQLite file (VAULT_PATH). Survives restarts. Every row is the whole
  placeholder map of one request, encrypted with AES-256-GCM under VAULT_KEY; the request id is the
  associated data, so a row copied under another id does not decrypt. Plaintext is never written to
  disk, rows expire after VAULT_TTL_SECONDS (24 h), and the file is created owner-only (0600).

`open_vault()` picks the store from the environment and fails closed: a VAULT_PATH without a
VAULT_KEY is refused, because a random key would make the stored maps unreadable after a restart.
Production would put the key in a KMS and the rows in Postgres (docker-compose `core` network).
Reversible placeholders are still personal data under GDPR and the DPDP Act.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

TTL_SECONDS = int(os.environ.get("VAULT_TTL_SECONDS", str(24 * 3600)))


class Vault:
    def __init__(self, key: bytes | None = None, ttl: int = TTL_SECONDS):
        env_key = os.environ.get("VAULT_KEY")
        self._aes = AESGCM(key or (bytes.fromhex(env_key) if env_key else AESGCM.generate_key(bit_length=256)))
        self._ttl = ttl
        self._store: dict[str, tuple[float, bytes, bytes]] = {}
        self._lock = threading.Lock()

    def put(self, mapping: dict[str, str], request_id: str | None = None) -> str:
        """Store a placeholder map; pass `request_id` to replace an existing request's map (human review)."""
        request_id = request_id or str(uuid.uuid4())
        nonce = os.urandom(12)
        blob = self._aes.encrypt(nonce, json.dumps(mapping, ensure_ascii=False).encode(), request_id.encode())
        with self._lock:
            self._purge()
            self._store[request_id] = (time.time() + self._ttl, nonce, blob)
        return request_id

    def get(self, request_id: str) -> dict[str, str] | None:
        with self._lock:
            self._purge()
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
        return len(self._store)

    def _purge(self) -> None:
        now = time.time()
        for rid in [r for r, (exp, _, _) in self._store.items() if exp < now]:
            del self._store[rid]


class VaultConfigError(RuntimeError):
    """The vault cannot start safely (for example a persistent path without a key)."""


def _key_from_hex(value: str) -> bytes:
    try:
        key = bytes.fromhex(value.strip())
    except ValueError:
        raise VaultConfigError("VAULT_KEY must be 64 hex characters") from None
    if len(key) != 32:
        raise VaultConfigError("VAULT_KEY must be 64 hex characters (256 bits)")
    return key


class SqliteVault:
    """Persistent vault in one SQLite file. Same interface as `Vault`."""

    persistent = True

    def __init__(self, path: str | Path, key: bytes, ttl: int = TTL_SECONDS):
        if len(key) != 32:
            raise VaultConfigError("the vault key must be 256 bits")
        self._aes = AESGCM(key)
        self._ttl = ttl
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            # create owner-only before SQLite opens it
            fd = os.open(self._path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA secure_delete=ON")  # overwrite deleted rows' pages
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS vault (request_id TEXT PRIMARY KEY, expires_at REAL NOT NULL,"
            " nonce BLOB NOT NULL, blob BLOB NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS vault_expiry ON vault (expires_at)")

    def put(self, mapping: dict[str, str], request_id: str | None = None) -> str:
        request_id = request_id or str(uuid.uuid4())
        nonce = os.urandom(12)
        blob = self._aes.encrypt(nonce, json.dumps(mapping, ensure_ascii=False).encode(), request_id.encode())
        with self._lock:
            self._purge()
            self._db.execute(
                "INSERT OR REPLACE INTO vault (request_id, expires_at, nonce, blob) VALUES (?, ?, ?, ?)",
                (request_id, time.time() + self._ttl, nonce, blob),
            )
        return request_id

    def get(self, request_id: str) -> dict[str, str] | None:
        with self._lock:
            self._purge()
            row = self._db.execute("SELECT nonce, blob FROM vault WHERE request_id = ?", (request_id,)).fetchone()
        if row is None:
            return None
        mapping: dict[str, str] = json.loads(self._aes.decrypt(row[0], row[1], request_id.encode()))
        return mapping

    def delete(self, request_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM vault WHERE request_id = ?", (request_id,))

    def __len__(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM vault").fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _purge(self) -> None:
        self._db.execute("DELETE FROM vault WHERE expires_at < ?", (time.time(),))


Vault.persistent = False  # type: ignore[attr-defined]


def open_vault() -> Vault | SqliteVault:
    """VAULT_PATH set: the persistent SQLite vault (needs VAULT_KEY). Otherwise the in-memory vault."""
    path = os.environ.get("VAULT_PATH", "").strip()
    if not path:
        return Vault()
    key = os.environ.get("VAULT_KEY", "").strip()
    if not key:
        raise VaultConfigError("VAULT_PATH is set but VAULT_KEY is not: refusing to start with a throwaway key")
    return SqliteVault(path, _key_from_hex(key))
