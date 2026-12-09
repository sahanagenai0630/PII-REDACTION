"""Keep placeholder maps in an encrypted file, so a reply can be restored after a restart.

    python examples/06_persistent_vault.py

By default the maps live in memory and are gone when the process ends. With vault_path and
vault_key they are kept in a SQLite file, encrypted with AES-256-GCM.

This example writes to a temporary folder and makes a throwaway key. In a real system the key
comes from your secret store, and it must not be kept next to the vault file: whoever has both can
read the real values. All values here are made up.
"""

import secrets
import tempfile
from pathlib import Path

from privacy_gateway import Gateway, UnknownRequest

LETTER = "Refund to IBAN DE89 3704 0044 0532 0130 00 and confirm to mira.falk@example.com."
REPLY = "The refund to [IBAN_1] is on its way. We wrote to [EMAIL_1]."


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        vault_path = Path(folder) / "vault.db"
        vault_key = secrets.token_hex(32)  # 64 hex characters = 256 bits

        # First process: mask and send. The map is written to the file.
        with Gateway("rules", vault_path=vault_path, vault_key=vault_key) as gw:
            masked = gw.redact(LETTER)
            gw.guard(masked)
            print("sent to the LLM: ", masked.text)
            request_id = masked.request_id

        # The file holds no readable value.
        raw = b"".join(p.read_bytes() for p in Path(folder).iterdir() if p.is_file())
        print("vault file has the email in clear text:", b"mira.falk@example.com" in raw)

        # Later, another process with the same file and key restores the reply.
        with Gateway("rules", vault_path=vault_path, vault_key=vault_key) as gw:
            print("restored reply:  ", gw.restore(request_id, REPLY).text)

            # Delete the map when you are done with it. It also expires on its own (24 hours by default).
            gw.forget(request_id)
            try:
                gw.restore(request_id, REPLY)
            except UnknownRequest:
                print("after forget():   the map is gone, restore raises UnknownRequest")


if __name__ == "__main__":
    main()
