"""Retrieval-augmented generation: a question and several retrieved documents in one prompt.

    python examples/04_conversation_rag.py

A Conversation gives every text one shared numbering, so the same email address is [EMAIL_1] in
the question and in every document, and the LLM can connect them. Nothing is stored and nothing
may be sent until commit() has passed the hold and outgoing checks.

All values here are made up. Rules detector: names are not masked without the model (see 02).
"""

from privacy_gateway import EgressBlocked, Gateway, Held

QUESTION = "Has the refund for mira.falk@example.com been paid?"
RETRIEVED = [
    "Ticket 1: customer mira.falk@example.com asked for a refund to IBAN DE89 3704 0044 0532 0130 00.",
    "Ticket 2: refund approved. Paid to IBAN DE89 3704 0044 0532 0130 00 on 3 March.",
]


def fake_llm(prompt: str) -> str:
    return "Yes. The refund for [EMAIL_1] was paid to [IBAN_1] on 3 March."


def main() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()

    question = conv.mask(QUESTION)
    documents = [conv.mask(doc) for doc in RETRIEVED]

    try:
        request_id = conv.commit()
    except (Held, EgressBlocked) as e:
        # Fail closed: do not build or send the prompt.
        print("not sent:", type(e).__name__, e)
        return

    prompt = "Answer from the documents only.\n\n" + "\n".join(documents) + "\n\nQuestion: " + question
    for line in prompt.splitlines():
        if line:
            print("sent to the LLM: ", line)

    reply = fake_llm(prompt)
    restored = gw.restore(request_id, reply)
    gw.forget(request_id)
    print("LLM reply:       ", reply)
    print("restored reply:  ", restored.text)


if __name__ == "__main__":
    main()
