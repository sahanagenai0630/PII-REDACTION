"""Token vault: placeholder -> original value, per request, encrypted at rest in memory, with a TTL.

POC scope: an in-process store. Each request's map is AES-256-GCM encrypted with a
key that never leaves this process (VAULT_KEY env var as 64 hex chars, or a random
key per process start). Nothing here is logged or sent out. Production would put
this in a database/KMS; reversible placeholders are still personal data under GDPR.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid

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
