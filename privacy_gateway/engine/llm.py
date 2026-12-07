"""LLM adapter. Only placeholder text ever reaches any provider.

The provider is chosen automatically (LLM_PROVIDER=auto, the default), local first:

  ollama    Ollama on this machine, default model qwen3.5:4b (Q4 GGUF). Runs as a system service,
            loads the model on demand: no API keys, quotas, rate limits or outages. Chosen because it
            was the only local option that answered in the letter's language and in the bank's voice
            (bake-off in README).
  llamacpp  llama.cpp `llama-server` (OpenAI-compatible API) with any GGUF, used if Ollama is not running
  stub      deterministic offline reply; used only if no local LLM is reachable (and in tests)
  gemini    Google Gemini (external). Never auto-selected: opt in with LLM_PROVIDER=gemini.

Before every call an egress guard re-scans the outgoing prompt with the rules detector; if any
structured ID is still visible the call is blocked (fail closed). The redaction still matters with a
local LLM: in production the LLM may be any external endpoint.
"""

from __future__ import annotations

import os
import re
import time

import httpx
from typing import Any

from privacy_gateway.engine import rules

LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:4b")
LLAMACPP_URL = os.environ.get("LLAMACPP_URL", os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8081"))
LOCAL_LLM_TIMEOUT = float(os.environ.get("LOCAL_LLM_TIMEOUT", "300"))
MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "350"))
PROVIDERS = ("auto", "ollama", "llamacpp", "stub", "gemini")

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
    "You are an assistant for a bank / insurance customer-service team. You write AS THE BANK, "
    "to or about the customer; never write as if you were the customer. "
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
    "US_SSN",
    "US_ITIN",
    "US_EIN",
    "US_ROUTING",
    "US_PASSPORT",
    "PHONE_US",
}


class EgressBlocked(Exception):
    def __init__(self, types: list[str]):
        super().__init__("outgoing prompt still contains personal data: " + ", ".join(types))
        self.types = types


def egress_guard(prompt: str) -> None:
    """Block if the rules still see any structured ID in the outgoing prompt (hard rule 6).

    Shape-only matches (validated=False, e.g. a PAN whose holder-type letter is wrong) block too:
    a mistyped ID is still somebody's ID (hard rule 5). Placeholders are never matched by the rules.
    """
    hits = sorted({s.type for s in rules.detect_ids(prompt) if s.type in GUARD_TYPES})
    if hits:
        raise EgressBlocked(hits)


class SyntheticOnlyRequired(RuntimeError):
    """Gemini's free tier may use prompts to improve Google's products: synthetic data only (hard rule 7)."""


def synthetic_only() -> bool:
    return os.environ.get("SYNTHETIC_ONLY", "").strip().lower() == "true"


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


def _get(url: str) -> dict[str, Any] | None:
    try:
        r = httpx.get(url, timeout=1.5)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


# If the configured model is not pulled, use the closest installed Qwen3.5 (4b first, then 2b as the
# CPU fallback named in docs/project_brief.md 11). Never a model from another family without the user choosing it.
OLLAMA_FALLBACKS = ("qwen3.5:4b", "qwen3.5:2b", "qwen3.5:9b", "qwen3.5:0.8b")


_LAST_OLLAMA: tuple[float, str] | None = None
OLLAMA_REMEMBER_SECONDS = 120.0


def ollama_model() -> str | None:
    """The Ollama model the round trip will use, or None if Ollama or every candidate is missing.

    A busy Ollama (writing a reply on CPU) can miss the 1.5 s status call. A model seen working in the
    last two minutes is still used then, so a slow status call never switches the provider mid-demo.
    """
    global OLLAMA_MODEL, _LAST_OLLAMA
    tags = _get(f"{OLLAMA_URL}/api/tags")
    if not tags:
        if _LAST_OLLAMA and time.monotonic() - _LAST_OLLAMA[0] < OLLAMA_REMEMBER_SECONDS:
            return _LAST_OLLAMA[1]
        return None
    installed = {m.get("name") for m in tags.get("models", [])}
    for name in (OLLAMA_MODEL, *OLLAMA_FALLBACKS):
        if name in installed:
            OLLAMA_MODEL = name
            _LAST_OLLAMA = (time.monotonic(), name)
            return name
    return None


def ollama_available() -> bool:
    return ollama_model() is not None


def llamacpp_model() -> str | None:
    if _get(f"{LLAMACPP_URL}/health") is None:
        return None
    data = (_get(f"{LLAMACPP_URL}/v1/models") or {}).get("data", [])
    return data[0]["id"] if data else "llama.cpp"


_CHOICE: tuple[float, str] | None = None
CHOICE_TTL_SECONDS = 20.0


def choose_provider() -> str:
    """Resolve LLM_PROVIDER=auto to the first local LLM that is up; stub if none.

    The answer is cached for 20 s: while Ollama is busy writing a reply its status call can be slow,
    and a status poll must not flip the provider to the stub in the middle of a demo.
    """
    global _CHOICE
    if LLM_PROVIDER != "auto":
        return LLM_PROVIDER
    now = time.monotonic()
    if _CHOICE is not None and now - _CHOICE[0] < CHOICE_TTL_SECONDS:
        return _CHOICE[1]
    if ollama_available():
        choice = "ollama"
    elif llamacpp_model():
        choice = "llamacpp"
    else:
        choice = "stub"
    _CHOICE = (now, choice)
    return choice


def describe(provider: str) -> str:
    return {
        "ollama": f"local · Ollama {OLLAMA_MODEL}",
        "llamacpp": f"local · llama.cpp {llamacpp_model() or ''}".strip(),
        "gemini": f"external · Gemini {GEMINI_MODEL}",
        "stub": "offline stub (no local LLM running)",
    }.get(provider, provider)


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def _messages(prompt: str, system: str | None = None) -> list[dict[str, str]]:
    return [{"role": "system", "content": system or SYSTEM_PROMPT}, {"role": "user", "content": prompt}]


def _ollama(
    prompt: str,
    system: str | None = None,
    schema: dict[str, Any] | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.3,
) -> tuple[str, str]:
    body: dict[str, Any] = {
        "model": OLLAMA_MODEL,
        "messages": _messages(prompt, system),
        "think": False,
        "stream": False,
        "keep_alive": "30m",  # keep the model in RAM between demo calls
        "options": {"temperature": temperature, "num_predict": max_tokens or MAX_TOKENS},
    }
    if schema is not None:
        body["format"] = schema  # Ollama structured output: the reply must match this JSON schema
        body["options"]["num_ctx"] = 8192
    resp = httpx.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=LOCAL_LLM_TIMEOUT)
    resp.raise_for_status()
    text = _THINK_RE.sub("", resp.json().get("message", {}).get("content") or "").strip()
    return text, f"ollama:{OLLAMA_MODEL}"


def _llamacpp(
    prompt: str,
    system: str | None = None,
    schema: dict[str, Any] | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.3,
) -> tuple[str, str]:
    body: dict[str, Any] = {
        "messages": _messages(prompt, system),
        "temperature": temperature,
        "max_tokens": max_tokens or MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},  # Qwen3: answer directly
    }
    if schema is not None:
        body["response_format"] = {"type": "json_object", "schema": schema}
    resp = httpx.post(f"{LLAMACPP_URL}/v1/chat/completions", json=body, timeout=LOCAL_LLM_TIMEOUT)
    resp.raise_for_status()
    j = resp.json()
    text = _THINK_RE.sub("", j["choices"][0]["message"].get("content") or "").strip()
    return text, f"llama.cpp:{j.get('model') or 'gguf'}"


def _gemini(prompt: str, system: str | None = None, schema: dict[str, Any] | None = None) -> tuple[str, str]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    extra: dict[str, Any] = {"response_mime_type": "application/json"} if schema is not None else {}
    config = types.GenerateContentConfig(system_instruction=system or SYSTEM_PROMPT, temperature=0.3, **extra)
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


def build_prompt(task: str, redacted_text: str) -> str:
    """The exact user prompt that leaves the network (the privacy run scans this same text)."""
    instruction = TASKS.get(task, TASKS["draft_reply"])
    return f'{instruction}\n\nCustomer letter:\n"""\n{redacted_text}\n"""'


def complete(task: str, redacted_text: str, provider: str | None = None) -> tuple[str, str]:
    """Return (reply, provider label). The egress guard runs first; raises EgressBlocked on a leak.

    `provider=None` or "auto" picks the first local LLM that is up. No silent fallback after a
    chosen provider fails: the caller sees the error.
    """
    prompt = build_prompt(task, redacted_text)
    egress_guard(prompt)
    return _dispatch(task, prompt, redacted_text, provider)


class BaselineRefused(RuntimeError):
    """The unredacted baseline was asked for outside its rules (docs/project_brief.md hard rule 6)."""


BASELINE_CALLS = 0  # counted and reported on their own line, never as a leak


def complete_baseline(task: str, original_text: str, canaries: frozenset[str], *, eval_run: bool) -> tuple[str, str]:
    """`baseline_unredacted` mode: the ORIGINAL synthetic letter, for the round-trip utility comparison only.

    Allowed only with SYNTHETIC_ONLY=true and only from an evaluation run. It skips the ID re-scan (the
    whole point is to send the unredacted text) but still refuses any letter that contains a canary
    value. Callers exclude canary letters; this is the second line of defence.
    """
    global BASELINE_CALLS
    if not eval_run:
        raise BaselineRefused("baseline mode is for evaluation runs only")
    if not synthetic_only():
        raise BaselineRefused("baseline mode needs SYNTHETIC_ONLY=true")
    if any(c and c in original_text for c in canaries):
        raise BaselineRefused("letter contains a canary value")
    BASELINE_CALLS += 1
    return _dispatch(task, build_prompt(task, original_text), original_text, None)


def chat(
    prompt: str,
    *,
    system: str,
    schema: dict[str, Any] | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.3,
    provider: str | None = None,
    offline: Any = None,
) -> tuple[str, str]:
    """General call for the MVP tasks (mvp/service.py). The egress guard runs first, as in complete().

    `schema` asks the provider for JSON of that shape (Ollama and llama.cpp enforce it while generating).
    `offline(prompt)` answers when no LLM is running (the stub); without it the stub refuses.
    """
    egress_guard(prompt)
    provider = choose_provider() if provider in (None, "auto") else provider
    if provider == "stub":
        if offline is None:
            raise RuntimeError("no LLM is running and this task has no offline answer")
        return str(offline(prompt)), "stub (offline)"
    if provider == "ollama":
        if ollama_model() is None:  # resolves the installed Qwen3.5 (4b, else 2b ...) before calling
            raise RuntimeError("Ollama is not running or no Qwen3.5 model is installed")
        return _ollama(prompt, system, schema, max_tokens, temperature)
    if provider in ("llamacpp", "local"):
        return _llamacpp(prompt, system, schema, max_tokens, temperature)
    if provider == "gemini":
        if not synthetic_only():
            raise SyntheticOnlyRequired("Gemini is refused unless SYNTHETIC_ONLY=true is set in .env")
        if not gemini_available():
            raise RuntimeError("GEMINI_API_KEY is not set (.env.secrets)")
        return _gemini(prompt, system, schema)
    raise ValueError(f"unknown LLM provider {provider!r}")


def _dispatch(task: str, prompt: str, letter: str, provider: str | None) -> tuple[str, str]:
    provider = choose_provider() if provider in (None, "auto") else provider
    if provider == "stub":
        return _stub(task, letter), "stub (offline)"
    if provider == "ollama":
        return _ollama(prompt)
    if provider in ("llamacpp", "local"):
        return _llamacpp(prompt)
    if provider == "gemini":
        if not synthetic_only():
            raise SyntheticOnlyRequired("Gemini is refused unless SYNTHETIC_ONLY=true is set in .env")
        if not gemini_available():
            raise RuntimeError("GEMINI_API_KEY is not set (.env.secrets)")
        return _gemini(prompt)
    raise ValueError(f"unknown LLM provider {provider!r}")
