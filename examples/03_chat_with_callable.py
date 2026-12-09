"""Gateway.chat: mask, check, call the LLM and restore in one call.

    python examples/03_chat_with_callable.py

The LLM here is a local stub function, so the example needs no network and no key. Any function
that takes the message list and returns text works the same way: wrap your own SDK call in one.
For an OpenAI-compatible endpoint use the built-in client instead:

    from privacy_gateway import OpenAICompatible
    llm = OpenAICompatible("https://llm.example/v1", "model-name", api_key_env="LLM_API_KEY")

All values here are made up. Rules detector: names are not masked without the model (see 02).
"""

from privacy_gateway import Gateway

MESSAGES = [
    {"role": "system", "content": "You are a bank assistant. Answer in one sentence."},
    {
        "role": "user",
        "content": "My card 4111 1111 1111 1111 was charged twice. Reach me at mira.falk@example.com.",
    },
]


def stub_llm(messages: list[dict]) -> str:
    """Your LLM call goes here. It receives the masked messages and returns the model's text."""
    for message in messages:
        print(f"sent to the LLM:  {message['role']}: {message['content']}")
    return "We have opened a dispute for card [CARD_1] and will write to [EMAIL_1]."


def main() -> None:
    gw = Gateway("rules")
    reply = gw.chat(MESSAGES, stub_llm)

    print("LLM reply:       ", reply.raw_reply)
    print("restored reply:  ", reply.text)
    print("complete:        ", reply.complete)
    # chat() has already forgotten the placeholder map; reply.request_id is only for your logs.


if __name__ == "__main__":
    main()
