#!/usr/bin/env bash
# Check that masking one text with the hybrid detector opens no network connection.
#
# Runs one hybrid redact (rules + the model pack on ONNX Runtime) under strace and looks at every
# connect() the process and its threads make, and at every sendto(), sendmsg() and sendmmsg() that
# names an address (a datagram can leave without a connect). Any of these to an IPv4 or IPv6 address
# that is not loopback fails the check (exit 1). Unix sockets are not network connections and are ignored.
#
# Why: the onnxruntime library contains a usage-telemetry client. The component sets
# ORT_DISABLE_TELEMETRY=1 before it loads onnxruntime; this script confirms on the wire that nothing
# leaves the machine. The text used is made up.
#
# Usage:  scripts/check_no_egress.sh [--require] [pack folder]
#   --require     a check that could not run is a failure (exit 77), not a pass. Use it wherever the
#                 result gates something: `make check-egress` and a release do.
#   pack folder   default: $PII_MODEL_PACK, else models/packs/gliner-multi-pii-v1-fp16
#   PYTHON        interpreter to use (default: .venv/bin/python, else python3)
#
# Exit codes: 0   nothing left this machine; without --require also when the check was skipped
#                 (strace or the pack is missing; the message says which)
#             1   a call to an address outside this machine was seen, or the redact itself failed
#             77  with --require: the check was skipped, so nothing was watched
set -euo pipefail

skipped=0
if [ "${1:-}" = "--require" ]; then
    skipped=77
    shift
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
pack="${1:-${PII_MODEL_PACK:-$root/models/packs/gliner-multi-pii-v1-fp16}}"
python="${PYTHON:-$root/.venv/bin/python}"
[ -x "$python" ] || python="$(command -v python3 || true)"

if ! command -v strace >/dev/null 2>&1; then
    echo "SKIPPED: strace is not installed, so connections cannot be watched."
    exit "$skipped"
fi
if [ ! -f "$pack/manifest.json" ] || [ ! -f "$pack/model.onnx" ]; then
    echo "SKIPPED: no model pack at $pack (pass a pack folder or set PII_MODEL_PACK)."
    exit "$skipped"
fi
if [ -z "$python" ]; then
    echo "SKIPPED: no Python interpreter found (set PYTHON)."
    exit "$skipped"
fi

trace="$(mktemp "${TMPDIR:-/tmp}/pg-egress.XXXXXX")"
trap 'rm -f "$trace"' EXIT

status=0
(
    cd "$root"
    PII_MODEL_PACK="$pack" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
        strace -f -qq -e trace=connect,sendto,sendmsg,sendmmsg -o "$trace" "$python" -c '
from privacy_gateway.engine import model
from privacy_gateway.engine.detect import detect

text = "Please call Eleanor Whitfield on 98450 12763 about claim CLM-2025-004817."
spans, _ = detect(text, "C", "en")
assert model.resolve_backend()[0] == "onnx", "the model pack was not used"
assert {s.type.value for s in spans} >= {"NAME", "PHONE_IN", "CLAIM_NO"}, "the hybrid detector did not run"
print("redact: ok,", len(spans), "spans")
'
) || status=$?

if [ "$status" -ne 0 ]; then
    echo "FAILED: the redact under strace exited with status $status (if strace may not trace here, that is the cause)."
    exit 1
fi

calls='(connect|sendto|sendmsg|sendmmsg)\('
total="$(grep -cE "$calls" "$trace" || true)"
inet="$(grep -E "$calls.*sa_family=AF_INET6?," "$trace" || true)"
outside="$(printf '%s\n' "$inet" | grep -vE 'inet_addr\("127\.|inet_pton\(AF_INET6, "::1"|inet_pton\(AF_INET6, "::ffff:127\.' | grep -v '^$' || true)"
outside_count="$(printf '%s' "$outside" | grep -cE "$calls" || true)"

echo "connect and send calls: $total in total, $(printf '%s' "$inet" | grep -cE "$calls" || true) naming an IP address, $outside_count not loopback"
if [ "$outside_count" -ne 0 ]; then
    echo "FAILED: the process tried to reach an address outside this machine:"
    printf '%s\n' "$outside" | sed -E 's/^[0-9]+ +//' | sort | uniq -c
    exit 1
fi
echo "OK: no connection outside this machine."
