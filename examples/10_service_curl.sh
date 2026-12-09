#!/usr/bin/env bash
# The HTTP service from any language: redact, guard, restore and forget with curl.
#
# Start the service first, in another shell. Rules mode needs no model pack:
#
#   pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"
#   export PG_API_KEYS="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
#   PG_DETECTOR=rules privacy-gateway serve --port 8200
#
# Then, in this shell, with the same PG_API_KEYS exported:
#
#   bash examples/10_service_curl.sh
#
# PG_URL changes the address (default http://127.0.0.1:8200). All values here are made up.
# This script is not run by the test suite. It was run by hand against the slim container image.
set -euo pipefail

PG_URL="${PG_URL:-http://127.0.0.1:8200}"
: "${PG_API_KEYS:?export PG_API_KEYS with a key the service accepts}"
KEY="${PG_API_KEYS%%,*}"   # the first key, if several are set

post() {  # post <path> <json body>
  curl --silent --show-error --fail-with-body \
    -H "Authorization: Bearer ${KEY}" -H "Content-Type: application/json" \
    -X POST "${PG_URL}$1" --data "$2"
}

field() {  # field <name>: read one string field from JSON on stdin
  python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}

echo "== health (no key needed)"
curl --silent --show-error "${PG_URL}/health"; echo

echo "== redact"
redacted="$(post /v1/redact '{"text": "Refund to IBAN DE89 3704 0044 0532 0130 00 and confirm to mira.falk@example.com."}')"
echo "${redacted}"
masked_text="$(echo "${redacted}" | field text)"
request_id="$(echo "${redacted}" | field request_id)"
held="$(echo "${redacted}" | field held)"

# A held text is returned, not refused: check the flag before sending the text anywhere.
if [ "${held}" != "False" ]; then
  echo "held for review: not sending"; exit 3
fi

echo "== guard (the last check before the text leaves)"
post /v1/guard "$(python3 -c 'import json,sys; print(json.dumps({"text": sys.argv[1]}))' "${masked_text}")"; echo

echo "== sent to the LLM: ${masked_text}"
llm_reply='The refund to [IBAN_1] is on its way. We wrote to [EMAIL_1].'   # your LLM call goes here

echo "== restore"
post /v1/restore "$(python3 -c 'import json,sys; print(json.dumps({"request_id": sys.argv[1], "text": sys.argv[2]}))' "${request_id}" "${llm_reply}")"; echo

echo "== forget (delete the placeholder map now)"
post /v1/forget "$(python3 -c 'import json,sys; print(json.dumps({"request_id": sys.argv[1]}))' "${request_id}")"; echo
