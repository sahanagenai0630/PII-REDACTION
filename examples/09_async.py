"""The gateway in asyncio code.

    python examples/09_async.py

Masking is CPU work. Called directly in a coroutine it would stop the event loop for every other
request. AsyncGateway runs each step in a worker thread and adds no logic of its own: the checks,
the holds and the errors are those of the synchronous Gateway.

The LLM here is a local async stub. All values here are made up.
"""

import asyncio

from privacy_gateway import Gateway
from privacy_gateway.aio import AsyncGateway

QUESTIONS = [
    "Where is the refund for IBAN DE89 3704 0044 0532 0130 00?",
    "Please send the statement to mira.falk@example.com.",
]


async def stub_llm(messages: list[dict]) -> str:
    """Your async LLM call goes here. It receives masked messages."""
    await asyncio.sleep(0)  # stands in for the network wait
    text = messages[-1]["content"]
    print("sent to the LLM: ", text)
    return "Noted: " + text


async def main() -> None:
    gw = AsyncGateway(Gateway("rules"))

    # Several requests at once: each gets its own placeholder numbering and its own map.
    replies = await asyncio.gather(*(gw.chat([{"role": "user", "content": q}], stub_llm) for q in QUESTIONS))
    for reply in replies:
        print("restored reply:  ", reply.text)

    # The single steps are there as well.
    masked = await gw.redact("Card 4111 1111 1111 1111.")
    print("sent to the LLM: ", masked.text)
    await gw.forget(masked.request_id)


if __name__ == "__main__":
    asyncio.run(main())
