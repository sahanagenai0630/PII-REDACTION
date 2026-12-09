"""What to do when the gateway is not sure: a held text, and a blocked one.

    python examples/05_handle_held.py

"Held" means the text was masked, but something in it still looks like it could be private, so a
person should look before it is sent. The gateway does not decide for you, and it does not send.

- redact() never raises for a held text: it returns held=True with the reasons.
- guard(redacted) and redacted.raise_if_held() raise Held, so the manual path fails closed.
- chat() and Conversation.commit() raise Held on their own.

All values here are made up.
"""

from privacy_gateway import EgressBlocked, Gateway, Held

# The 12-digit order reference has the shape of an Aadhaar number but fails its checksum, and no
# word next to it says what it is. The rules cannot tell, so the text is held.
UNSURE = "My card 4111 1111 1111 1111 was charged twice. Order reference 482915730264."
CLEAN = "My card 4111 1111 1111 1111 was charged twice. Write to mira.falk@example.com."


def send(text: str) -> None:
    print("sent to the LLM: ", text)


def main() -> None:
    gw = Gateway("rules")

    # 1. A clean text passes both checks.
    clean = gw.redact(CLEAN)
    gw.guard(clean)
    send(clean.text)
    gw.forget(clean.request_id)

    # 2. A held text: guard() raises, so nothing is sent.
    unsure = gw.redact(UNSURE)
    print("held:            ", unsure.held, unsure.hold_reasons, unsure.leftovers)
    try:
        gw.guard(unsure)
        send(unsure.text)
    except Held as e:
        # Reasons and leftovers are names, never values: they are safe to log.
        print("not sent (Held): ", ", ".join(e.reasons), "|", ", ".join(e.leftovers))
        # Typical handling: put the item in a review queue, or answer without the LLM.

    # 3. The same check as a one-liner, for code that prefers to chain calls.
    try:
        unsure.raise_if_held()
    except Held:
        print("raise_if_held(): raised Held as well")

    # 4. After a person has looked, one named reason can be allowed for this text. Everything
    #    else still stops it, and the outgoing check for visible IDs still runs.
    gw.guard(unsure, allow_held={"unvalidated_shape_no_cue"})
    print("after review, with that one reason allowed:")
    send(unsure.text)
    gw.forget(unsure.request_id)

    # 5. EgressBlocked: an identifier is visible in text about to leave. This happens when text
    #    bypasses redact(), for example a prompt template that had a real value pasted into it.
    try:
        gw.guard("Summarise the complaint from mira.falk@example.com.")
    except EgressBlocked as e:
        print("not sent (EgressBlocked):", ", ".join(e.types))


if __name__ == "__main__":
    main()
