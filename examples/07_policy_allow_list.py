"""A policy: values that are not private in your setting stay visible.

    python examples/07_policy_allow_list.py

Without a policy the gateway masks every email address, including your own public support address.
The LLM then cannot tell the customer where to write. An allow list names the values that may stay.
Leaving a value visible is your decision: the hold logic and the outgoing check stop looking at
exactly those values, and still look at everything else.

All values here are made up.
"""

from privacy_gateway import Gateway
from privacy_gateway.policy import Policy

TEXT = "The customer mira.falk@example.com should send the form to support@northwind-bank.example."


def main() -> None:
    plain = Gateway("rules")
    masked = plain.redact(TEXT)
    print("without a policy, sent to the LLM: ", masked.text)
    plain.forget(masked.request_id)

    policy = Policy(allow=("support@northwind-bank.example",))
    gw = Gateway("rules", policy=policy)
    masked = gw.redact(TEXT)
    gw.guard(masked)  # the allowed address does not trip the outgoing check
    print("with the allow list, sent to the LLM: ", masked.text)
    gw.forget(masked.request_id)


if __name__ == "__main__":
    main()
