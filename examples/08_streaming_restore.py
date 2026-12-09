"""Restore a reply that arrives in chunks.

    python examples/08_streaming_restore.py

A streamed reply can cut a placeholder anywhere: one chunk ends with "[EMA" and the next starts
with "IL_1]". A StreamRestorer holds back the end of the text for as long as it could still become
a placeholder, and returns everything before it with the real values put back.

All values here are made up.
"""

from privacy_gateway import Gateway
from privacy_gateway.streaming import StreamRestorer

LETTER = "Refund to IBAN DE89 3704 0044 0532 0130 00 and confirm to mira.falk@example.com."
# What a streaming LLM might send back, cut in awkward places on purpose.
CHUNKS = ["The refund goes to [IB", "AN_1]. We will con", "firm to [EMA", "IL_", "1] today."]


def main() -> None:
    gw = Gateway("rules")
    masked = gw.redact(LETTER)
    gw.guard(masked)
    print("sent to the LLM: ", masked.text)

    restorer = StreamRestorer(gw, masked.request_id)
    shown = ""
    for chunk in CHUNKS:
        out = restorer.feed(chunk)
        print(f"chunk {chunk!r:24} -> shown to the user: {out!r}")
        shown += out
    tail = restorer.flush()  # the stream has ended: release whatever was still held back
    print(f"flush()                        -> shown to the user: {tail!r}")
    shown += tail

    gw.forget(masked.request_id)
    print("restored reply:  ", shown)
    print("restored:        ", ", ".join(restorer.restored))


if __name__ == "__main__":
    main()
