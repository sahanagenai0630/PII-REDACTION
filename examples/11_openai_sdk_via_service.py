"""An existing OpenAI-SDK application behind the gateway service: only the base URL and key change.

NOT RUN BY THE TEST SUITE. It needs the `openai` package, a running gateway service and an
answering LLM behind it, none of which the tests have. It was not run against a real LLM.

    pip install openai "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"

    # shell 1: the gateway, pointed at your OpenAI-compatible LLM endpoint
    export PG_API_KEYS=<a random key for callers, 16 characters or more>
    export PG_UPSTREAM_URL=https://llm.example/v1
    export PG_UPSTREAM_API_KEY=<the key of that endpoint>
    privacy-gateway serve --port 8200

    # shell 2: this script, with the same PG_API_KEYS
    python examples/11_openai_sdk_via_service.py

The application sends real text to the gateway on your own network. The gateway masks it, sends
the masked text to the LLM, and puts the real values back into the reply. The LLM's own key stays
in the gateway; the application never has it. All values here are made up.
"""

import os
import sys

try:
    from openai import APIStatusError, OpenAI
except ImportError:
    print("This example needs the OpenAI SDK: pip install openai")
    sys.exit(0)

GATEWAY_URL = os.environ.get("PG_URL", "http://127.0.0.1:8200")


def main() -> int:
    key = os.environ.get("PG_API_KEYS", "").split(",")[0].strip()
    if not key:
        print("Set PG_API_KEYS to a key the gateway accepts.")
        return 0

    client = OpenAI(base_url=f"{GATEWAY_URL}/v1", api_key=key)  # the only two lines that change
    try:
        completion = client.chat.completions.create(
            model="model-name",  # passed to the LLM, unless the gateway sets PG_UPSTREAM_MODEL
            messages=[
                {"role": "system", "content": "You are a bank assistant. Answer in one sentence."},
                {
                    "role": "user",
                    "content": "My card 4111 1111 1111 1111 was charged twice. Reach me at mira.falk@example.com.",
                },
            ],
        )
    except APIStatusError as e:
        # The gateway's errors have a code. 422 "held" and "egress_blocked" mean nothing was sent:
        # do not retry the same text, route it to a person instead.
        body = e.body if isinstance(e.body, dict) else {}
        print(f"refused by the gateway: HTTP {e.status_code}, code {body.get('code')!r}")
        return 1

    print(completion.choices[0].message.content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
