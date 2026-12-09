"""The hybrid detector: rules for identifiers, the name model for names, addresses and dates of birth.

    pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"
    privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz
    python examples/02_hybrid_with_pack.py

Without the [ner] extra or without a model pack this script says so and exits with code 0. The
Gateway itself never falls back to rules quietly: it raises ModelUnavailable, which is caught here
only to print the message. Loading the model takes several seconds and about 2 GB of memory.
All values here are made up.
"""

import sys

from privacy_gateway import Gateway, ModelPackError, ModelUnavailable

LETTER = (
    "Dear team, my name is Eleanor Whitfield and I live at 14 Larch Lane, Leeds. "
    "Please update the email on my account to eleanor.whitfield@example.com."
)


def main() -> int:
    try:
        gw = Gateway()  # "hybrid" is the default
    except (ModelUnavailable, ModelPackError) as e:
        print("The hybrid detector is not available here, so this example did not run.")
        print("Reason:", e)
        print("Install the [ner] extra and a model pack, or set PG_MODEL_PACK to a pack folder.")
        return 0

    masked = gw.redact(LETTER)
    print("original:        ", LETTER)
    print("sent to the LLM: ", masked.text)
    for span, placeholder in zip(masked.spans, masked.placeholders):
        print(f"  {placeholder:12s} {span.type.value:10s} found by {span.source.value}")
    if masked.held:
        print("held for review: ", ", ".join(masked.hold_reasons))
    gw.forget(masked.request_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
