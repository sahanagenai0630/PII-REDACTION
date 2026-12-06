#!/usr/bin/env bash
# Smoke test for the running Docker stack (make deploy, then make deploy-test). Synthetic data only.
# Each check prints PASS or FAIL; the script exits non-zero if any check fails.
set -uo pipefail
cd "$(dirname "$0")/.."
BASE=${BASE:-http://127.0.0.1:${GATEWAY_PORT:-8000}}
DC="docker compose --env-file .env.secrets"
fails=0
pass() { printf '  PASS  %s\n' "$1"; }
fail() { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

export LETTER=$'Dear Sir,\nI am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 3588 1399 8697.\nPlease call me on +91 98450 12763.\nRegards,\nRajesh Kumar'
body_for() { python3 -c "import json,os,sys; print(json.dumps({'text': os.environ['LETTER'], 'system': 'C', **({'task': sys.argv[1]} if len(sys.argv) > 1 else {})}))" "$@"; }
VALUES=("AKRPK4821M" "3588 1399 8697" "98450 12763" "Rajesh Kumar")

echo "Privacy Gateway smoke test against $BASE"

echo "1. Stack is up"
health=$(curl -fsS -m 10 "$BASE/health" || echo '{}')
check "health: every component ok (detector, model, ollama, vault, proxy)" \
  "[ \"\$(echo '$health' | json 'd.get(\"status\")')\" = ok ]"
check "UI page served with a Content-Security-Policy header" \
  "curl -fsS -m 10 -D - -o /dev/null $BASE/ | grep -qi '^content-security-policy'"

echo "2. Roles"
session=$(curl -fsS -m 10 "$BASE/demo/session" || echo '{}')
OFFICER=$(echo "$session" | json 'd.get("officer","")')
VIEWER=$(echo "$session" | json 'd.get("viewer","")')
check "demo role keys handed to this machine's browser" "[ -n '$OFFICER' ] && [ -n '$VIEWER' ]"

echo "3. Redaction"
body=$(body_for)
red=$(curl -fsS -m 60 "$BASE/redact" -H "X-API-Key: $OFFICER" -H 'Content-Type: application/json' -d "$body" || echo '{}')
RID=$(echo "$red" | json 'd.get("request_id","")')
redacted=$(echo "$red" | json 'd.get("redacted_text","")')
leaked=0
for v in "${VALUES[@]}"; do case "$redacted" in *"$v"*) leaked=1 ;; esac; done
check "redacted text has placeholders and none of the real values" "[ -n '$RID' ] && [ $leaked = 0 ] && echo '$redacted' | grep -q '\[PAN_1\]'"

echo "4. Round trip through the local LLM (can take a minute on CPU)"
rt_body=$(body_for classify_intent)
rt=$(curl -fsS -m 300 "$BASE/roundtrip" -H "X-API-Key: $OFFICER" -H 'Content-Type: application/json' -d "$rt_body" || echo '{}')
reply=$(echo "$rt" | json 'd.get("llm_reply") or ""')
restored=$(echo "$rt" | json 'd.get("restored_text") or ""')
leaked=0
for v in "${VALUES[@]}"; do case "$reply" in *"$v"*) leaked=1 ;; esac; done
check "LLM answered, its reply holds no real value, restored reply exists" "[ -n \"\$reply\" ] && [ $leaked = 0 ] && [ -n \"\$restored\" ]"

echo "5. Restore is privileged"
code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$BASE/restore" -H "X-API-Key: $VIEWER" -H 'Content-Type: application/json' \
  -d "{\"request_id\":\"$RID\",\"text\":\"[PAN_1]\"}")
check "viewer role is refused restore (403)" "[ '$code' = 403 ]"

echo "6. Vault survives a gateway restart"
$DC restart gateway >/dev/null 2>&1
for _ in $(seq 1 60); do curl -fsS -m 3 "$BASE/health" >/dev/null 2>&1 && break; sleep 3; done
session=$(curl -fsS -m 10 "$BASE/demo/session" || echo '{}')
OFFICER=$(echo "$session" | json 'd.get("officer","")')
back=$(curl -fsS -m 10 "$BASE/restore" -H "X-API-Key: $OFFICER" -H 'Content-Type: application/json' \
  -d "{\"request_id\":\"$RID\",\"text\":\"PAN [PAN_1]\"}" | json 'd.get("restored_text","")')
check "restore after restart puts the PAN back" "[ '$back' = 'PAN AKRPK4821M' ]"

echo "7. Network isolation"
check "gateway cannot reach the internet" \
  "! $DC exec -T gateway python -c \"import urllib.request; urllib.request.urlopen('https://huggingface.co', timeout=5)\" >/dev/null 2>&1"
check "ollama cannot reach the internet" \
  "! $DC exec -T ollama bash -c 'timeout 5 bash -c \"echo > /dev/tcp/1.1.1.1/443\"' >/dev/null 2>&1"
check "gateway port is not published on the host (only the proxy's, on 127.0.0.1)" \
  "! docker port \$($DC ps -q gateway) 2>/dev/null | grep -q . && docker port \$($DC ps -q proxy) | grep -q '^8080/tcp -> 127.0.0.1:'"

echo "8. Container hardening"
check "gateway runs as a non-root user with a read-only filesystem" \
  "[ \"\$($DC exec -T gateway id -u)\" != 0 ] && ! $DC exec -T gateway sh -c 'touch /app/x' >/dev/null 2>&1"
logs=$($DC logs gateway 2>&1)
leaked=0
for v in "${VALUES[@]}"; do case "$logs" in *"$v"*) leaked=1 ;; esac; done
check "gateway logs carry no letter values" "[ $leaked = 0 ]"

echo "9. MVP (/v2): any content, files, chats, the extension"
session=$(curl -fsS -m 10 "$BASE/demo/session" || echo '{}')
OFFICER=$(echo "$session" | json 'd.get("officer","")')
v2() { curl -fsS -m 120 "$BASE/v2/$1" -H "X-API-Key: $OFFICER" -H 'Content-Type: application/json' -d "$2" || echo '{}'; }
check "MVP routes are served (/v2/info)" "curl -fsS -m 10 -o /dev/null $BASE/v2/info -H 'X-API-Key: $OFFICER'"
m1=$(v2 analyse '{"text":"I am Rebecca Stone, SSN 123-45-6789, call (415) 555-0134.","task":"redact_only","conversation":"new"}')
masked=$(echo "$m1" | json 'd.get("masked_text","")')
CID=$(echo "$m1" | json 'd.get("request_id","")')
check "a US review is masked (name, SSN, phone) with no real value left" \
  "echo '$masked' | grep -q '\[NAME_1\]' && echo '$masked' | grep -q '\[SSN_1\]' && ! echo '$masked' | grep -q -e 'Rebecca' -e '123-45-6789' -e '555-0134'"
m2=$(v2 analyse "{\"text\":\"Rebecca Stone wrote again.\",\"task\":\"redact_only\",\"conversation\":\"$CID\"}")
check "one numbering per chat: the same person keeps [NAME_1] in the next message" \
  "[ \"\$(echo '$m2' | json 'd.get(\"masked_text\",\"\")')\" = '[NAME_1] wrote again.' ]"
printf 'Name: Rebecca Stone\nEmail: rebecca.stone@example.com\n' > .pg_smoke.txt
doc=$(curl -fsS -m 120 "$BASE/v2/documents" -H "X-API-Key: $OFFICER" -F "file=@.pg_smoke.txt;type=text/plain" || echo '{}')
rm -f .pg_smoke.txt
check "an uploaded file is read and masked" \
  "echo '$doc' | json '\" \".join(p[\"masked_text\"] for p in d.get(\"pages\",[]))' | grep -q '\[EMAIL_1\]'"
big=$(python3 -c "import json; print(json.dumps({'text': 'x' * 300000, 'task': 'redact_only'}))")
code=$(curl -s -o /dev/null -w '%{http_code}' -m 30 "$BASE/v2/analyse" -H "X-API-Key: $OFFICER" -H 'Content-Type: application/json' -d "$big")
check "bodies over 256 KB reach the gateway on /v2 (files up to 25 MB), not refused by the proxy" "[ '$code' != 413 ]"
check "the browser extension downloads from the app" \
  "[ \"\$(curl -fsS -m 30 -o /dev/null -w '%{size_download}' $BASE/v2/extension.zip)\" -gt 10000 ]"
check "the company word list can be saved (writable volume)" "$DC exec -T gateway sh -c 'test -w /data/runtime'"

echo
if [ "$fails" = 0 ]; then echo "All checks passed."; else echo "$fails check(s) failed."; fi
exit "$fails"
