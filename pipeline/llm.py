"""External LLM adapter: Gemini (google-genai) with an offline stub fallback.

Only placeholder text ever reaches this module. Before every call an egress
guard re-scans the outgoing prompt with the rules detector; if any structured ID
is still visible the call is blocked (fail closed).
"""

from __future__ import annotations

import os
import re

from pipeline import rules

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

SYSTEM_PROMPT = (
    "You are an assistant for a bank / insurance customer-service team. "
    "Personal data in the customer's message has been replaced with placeholders such as [NAME_1], [PAN_1], "
    "[ACCT_1], [PHONE_1]. Rules: (1) copy placeholders exactly as written, including the square brackets; "
    "(2) never invent new placeholders or guess the hidden values; (3) never ask for the hidden values. "
    "Reply in the same language as the customer's message."
)

TASKS = {
    "draft_reply": "Draft a short, polite reply to this customer letter that addresses their request. Address the customer by name placeholder.",
    "summarise": "Summarise this customer letter in 3 bullet points for a case worker. Keep every placeholder that matters.",
    "classify_intent": "Classify the intent of this letter as one of: complaint, claim, detail_update, charge_dispute, other. "
    "Answer with the label, then one sentence explaining why, mentioning the customer placeholder.",
}

# Structured-ID types the egress guard blocks on (names/addresses are too fuzzy to block on).
GUARD_TYPES = {
    "PAN",
    "AADHAAR",
    "CARD",
    "IBAN",
    "EMAIL",
    "PHONE_IN",
    "PHONE_EU",
    "DE_TAXID",
    "FR_NIR",
    "ES_DNI",
    "UPI",
    "IFSC",
}


class EgressBlocked(Exception):
    def __init__(self, types: list[str]):
        super().__init__("outgoing prompt still contains personal data: " + ", ".join(types))
        self.types = types


def egress_guard(prompt: str) -> None:
    hits = sorted(
        {s.type for s in rules.detect_ids(prompt) if s.type in GUARD_TYPES and (s.validated or s.validated is None)}
    )
    if hits:
        raise EgressBlocked(hits)


def gemini_available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def _stub(task: str, prompt: str) -> str:
    names = re.findall(r"\[NAME_\d+\]", prompt)
    who = names[0] if names else "Customer"
    others = sorted(set(re.findall(r"\[(?:ACCT|CARD|POLICY|CLAIM|PHONE|EMAIL)_\d+\]", prompt)))
    refs = ", ".join(others[:3]) or "your request"
    if task == "summarise":
        return f"- Customer {who} has written about {refs}.\n- They want the issue resolved quickly.\n- Contact details are on file."
    if task == "classify_intent":
        return f"complaint — {who} reports a problem regarding {refs}."
    return (
        f"Dear {who},\n\nThank you for contacting us about {refs}. We have logged your request and a case officer "
        f"will get back to you within two working days.\n\nKind regards,\nCustomer Care"
    )


def complete(task: str, redacted_text: str, use_stub: bool = False) -> tuple[str, str]:
    """Return (reply, provider). The egress guard runs first; raises EgressBlocked on a leak."""
    instruction = TASKS.get(task, TASKS["draft_reply"])
    prompt = f'{instruction}\n\nCustomer letter:\n"""\n{redacted_text}\n"""'
    egress_guard(prompt)
    if use_stub or not gemini_available():
        return _stub(task, redacted_text), "stub (offline)"
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    resp = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.3),
    )
    return (resp.text or "").strip(), f"gemini:{GEMINI_MODEL}"
