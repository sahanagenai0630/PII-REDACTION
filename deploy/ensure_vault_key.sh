#!/usr/bin/env bash
# Make sure .env.secrets (git-ignored, owner-only) holds a 256-bit VAULT_KEY for the gateway's vault.
# Never prints the key. Losing it makes the stored placeholder maps unreadable, which is by design.
set -euo pipefail
cd "$(dirname "$0")/.."
f=.env.secrets
if [ ! -f "$f" ]; then
  touch "$f"
fi
chmod 600 "$f"
if grep -q '^VAULT_KEY=' "$f"; then
  echo "VAULT_KEY already in $f"
else
  key=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  [ -s "$f" ] && [ "$(tail -c1 "$f")" != "" ] && echo >> "$f"
  echo "VAULT_KEY=$key" >> "$f"
  echo "created VAULT_KEY in $f (keep it out of git)"
fi
