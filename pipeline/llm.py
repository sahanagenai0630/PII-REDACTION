"""LLM adapter with three providers; only placeholder text ever reaches any of them.

  local   llama.cpp `llama-server` (OpenAI-compatible API) running a quantized GGUF,
          e.g. Qwen3-1.7B-Instruct Q4_K_M, on this machine (default)
  gemini  Google Gemini via google-genai (external; synthetic data only)
  stub    deterministic offline reply, for tests and CI

The redaction still matters with a local LLM: in production the "LLM" may be any
external endpoint, and the egress guard is the same either way. Before every call an egress
guard re-scans the outgoing prompt with the rules detector; if any structured ID
is still visible the call is blocked (fail closed).
"""

from __future__ import annotations

import os
import re
import time

import httpx

from pipeline import rules

LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "local")
LOCAL_LLM_URL = os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8081")
LOCAL_LLM_TIMEOUT = float(os.environ.get("LOCAL_LLM_TIMEOUT", "180"))
PROVIDERS = ("local", "gemini", "stub")

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
# Tried in order when the main model is overloaded (503) or rate-limited (429).
FALLBACK_MODELS = [
    m.strip()
    for m in os.environ.get("GEMINI_FALLBACK_MODELS", "gemini-3.7-flash,gemini-3.5-flash,gemini-flash-latest").split(
        ","
    )
    if m.strip()
]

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


def local_available() -> bool:
    try:
        return httpx.get(f"{LOCAL_LLM_URL}/health", timeout=1.5).status_code == 200
    except httpx.HTTPError:
        return False


def local_model_name() -> str | None:
    try:
        data = httpx.get(f"{LOCAL_LLM_URL}/v1/models", timeout=1.5).json().get("data", [])
        return data[0]["id"] if data else None
    except (httpx.HTTPError, ValueError, KeyError):
        return None


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def _local(prompt: str) -> tuple[str, str]:
    resp = httpx.post(
        f"{LOCAL_LLM_URL}/v1/chat/completions",
        json={
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 400,
            # Qwen3: answer directly, no thinking block
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=LOCAL_LLM_TIMEOUT,
    )
    resp.raise_for_status()
    j = resp.json()
    text = _THINK_RE.sub("", j["choices"][0]["message"].get("content") or "").strip()
    return text, f"local:{j.get('model') or local_model_name() or 'llama.cpp'}"


def _gemini(prompt: str) -> tuple[str, str]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    config = types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.3)
    last_err: Exception | None = None
    # Only the already-redacted prompt is ever retried or sent to a fallback model.
    for model_name in [GEMINI_MODEL, *[m for m in FALLBACK_MODELS if m != GEMINI_MODEL]]:
        for attempt in range(2):
            try:
                resp = client.models.generate_content(model=model_name, contents=prompt, config=config)
                return (resp.text or "").strip(), f"gemini:{model_name}"
            except Exception as e:  # 429 / 5xx: brief backoff, then the next model
                last_err = e
                code = getattr(e, "code", None)
                if code not in (429, 500, 503, 504):
                    break
                time.sleep(1.5 * (attempt + 1))
    raise last_err or RuntimeError("no Gemini model answered")


def complete(task: str, redacted_text: str, provider: str | None = None) -> tuple[str, str]:
    """Return (reply, provider label). The egress guard runs first; raises EgressBlocked on a leak.

    No silent fallback between providers: if the chosen one fails, the caller sees the error.
    """
    instruction = TASKS.get(task, TASKS["draft_reply"])
    prompt = f'{instruction}\n\nCustomer letter:\n"""\n{redacted_text}\n"""'
    egress_guard(prompt)
    provider = provider or LLM_PROVIDER
    if provider == "stub":
        return _stub(task, redacted_text), "stub (offline)"
    if provider == "gemini":
        if not gemini_available():
            raise RuntimeError("GEMINI_API_KEY is not set (.env.secrets)")
        return _gemini(prompt)
    if provider == "local":
        return _local(prompt)
    raise ValueError(f"unknown LLM provider {provider!r}")
