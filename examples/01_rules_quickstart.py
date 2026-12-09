"""The three steps by hand: redact, send, restore. Rules detector, no model, no network.

    pip install privacy_gateway-0.1.0-py3-none-any.whl
    python examples/01_rules_quickstart.py

The rules detector finds identifiers and contact details (IBAN, PAN, cards, emails, phone numbers
and more). It does NOT find names and addresses: for those see 02_hybrid_with_pack.py.
All values here are made up.
"""

from privacy_gateway import Gateway

LETTER = (
    "Please refund the fee to IBAN DE89 3704 0044 0532 0130 00. "
    "My PAN is ABCPE1234F. Write to mira.falk@example.com or call +91 98765 43210."
)


def fake_llm(prompt: str) -> str:
    """Stands in for your own LLM call. It only ever sees placeholders."""
    return "We will send the refund to [IBAN_1] and confirm by email to [EMAIL_1]."


def main() -> None:
    gw = Gateway("rules")

    # 1. mask
    masked = gw.redact(LETTER)
    print("original:        ", LETTER)
    print("sent to the LLM: ", masked.text)
    print("found:           ", ", ".join(masked.placeholders))

    # 2. check, then send. guard() raises Held or EgressBlocked when the text must not leave.
    gw.guard(masked)
    reply = fake_llm(masked.text)
    print("LLM reply:       ", reply)

    # 3. put the real values back, then delete the placeholder map
    restored = gw.restore(masked.request_id, reply)
    gw.forget(masked.request_id)
    print("restored reply:  ", restored.text)


if __name__ == "__main__":
    main()
