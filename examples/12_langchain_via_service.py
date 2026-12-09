"""A LangChain application behind the gateway service: only the base URL and key change.

NOT RUN BY THE TEST SUITE. It needs `langchain-openai`, a running gateway service and an answering
LLM behind it, none of which the tests have. It was not run against a real LLM.

    pip install langchain-openai "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"

Start the gateway as described in 11_openai_sdk_via_service.py, then:

    python examples/12_langchain_via_service.py

Streaming note: with `streaming=True` the gateway still answers in one piece, because the reply is
restored whole. All values here are made up.

To mask inside the Python process instead of going through the service, see
`privacy_gateway.integrations` (the `langchain` extra).
"""

import os
import sys

try:
    from langchain_openai import ChatOpenAI
except ImportError:
    print("This example needs langchain-openai: pip install langchain-openai")
    sys.exit(0)

GATEWAY_URL = os.environ.get("PG_URL", "http://127.0.0.1:8200")


def main() -> int:
    key = os.environ.get("PG_API_KEYS", "").split(",")[0].strip()
    if not key:
        print("Set PG_API_KEYS to a key the gateway accepts.")
        return 0

    llm = ChatOpenAI(base_url=f"{GATEWAY_URL}/v1", api_key=key, model="model-name")
    reply = llm.invoke(
        [
            ("system", "You are a bank assistant. Answer in one sentence."),
            ("human", "Please send my statement to mira.falk@example.com. My PAN is ABCPE1234F."),
        ]
    )
    print(reply.content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
