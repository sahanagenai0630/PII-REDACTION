"""The POC's LLM adapter. Only placeholder text ever reaches any provider.

This is demo and evaluation code, not part of the installable component: the component ships no LLM
and no provider, the host system passes its own (privacy_gateway.llm_client). It lives here so the
wheel carries no provider code and no path that sends original text.

The provider is chosen automatically (LLM_PROVIDER=auto, the default), local first:

  ollama    Ollama on this machine, default model qwen3.5:4b (Q4 GGUF). Runs as a system service,
            loads the model on demand: no API keys, quotas, rate limits or outages. Chosen because it
            was the only local option that answered in the letter's language and in the bank's voice
            (bake-off in README).
  llamacpp  llama.cpp `llama-server` (OpenAI-compatible API) with any GGUF, used if Ollama is not running
  stub      deterministic offline reply; used only if no local LLM is reachable (and in tests)
  gemini    Google Gemini (external). Never auto-selected: opt in with LLM_PROVIDER=gemini.

Before every call the egress guard (privacy_gateway.engine.guard) re-scans the outgoing prompt with
the rules detector; if any structured ID is still visible the call is blocked (fail closed). The
redaction still matters with a local LLM: in production the LLM may be any external endpoint.

The Ollama address, model and model lookup are the checker's (privacy_gateway.engine.escalate): there
is one copy. OLLAMA_URL, OLLAMA_MODEL, _LAST_OLLAMA and _get on this module read and write the
values in that module, so code and tests that set them here keep working.
"""

from __future__ import annotations

import os
import re
import sys
import time
from collections.abc import Callable
from types import ModuleType
from typing import Any

import httpx

from privacy_gateway.engine import escalate as _checker
from privacy_gateway.engine.escalate import OLLAMA_FALLBACKS, OLLAMA_REMEMBER_SECONDS, ollama_model
from privacy_gateway.engine.guard import GUARD_TYPES, EgressBlocked, egress_guard

__all__ = [
    "GUARD_TYPES",
    "OLLAMA_FALLBACKS",
    "OLLAMA_REMEMBER_SECONDS",
    "BaselineRefused",
    "EgressBlocked",
    "SyntheticOnlyRequired",
    "build_prompt",
    "choose_provider",
    "complete",
    "complete_baseline",
    "describe",
    "egress_guard",
    "gemini_available",
    "llamacpp_model",
    "ollama_available",
    "ollama_model",
    "synthetic_only",
]

# Forwarded to privacy_gateway.engine.escalate by _Forwarding at the end of this file. Declared here
# so the type checker knows the names; they are never stored on this module.
OLLAMA_URL: str
OLLAMA_MODEL: str
_LAST_OLLAMA: tuple[float, str] | None
_get: Callable[[str], dict[str, Any] | None]

LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto")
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


def ollama_available() -> bool:
    return ollama_model() is not None


def llamacpp_model() -> str | None:
    if _checker._get(f"{LLAMACPP_URL}/health") is None:
        return None
    data = (_checker._get(f"{LLAMACPP_URL}/v1/models") or {}).get("data", [])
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
        "ollama": f"local · Ollama {_checker.OLLAMA_MODEL}",
        "llamacpp": f"local · llama.cpp {llamacpp_model() or ''}".strip(),
        "gemini": f"external · Gemini {GEMINI_MODEL}",
        "stub": "offline stub (no local LLM running)",
    }.get(provider, provider)


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def _messages(prompt: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]


def _ollama(prompt: str) -> tuple[str, str]:
    resp = httpx.post(
        f"{_checker.checker_url()}/api/chat",
        json={
            "model": _checker.OLLAMA_MODEL,
            "messages": _messages(prompt),
            "think": False,
            "stream": False,
            "keep_alive": "30m",  # keep the model in RAM between demo calls
            "options": {"temperature": 0.3, "num_predict": MAX_TOKENS},
        },
        timeout=LOCAL_LLM_TIMEOUT,
    )
    resp.raise_for_status()
    text = _THINK_RE.sub("", resp.json().get("message", {}).get("content") or "").strip()
    return text, f"ollama:{_checker.OLLAMA_MODEL}"


def _llamacpp(prompt: str) -> tuple[str, str]:
    resp = httpx.post(
        f"{LLAMACPP_URL}/v1/chat/completions",
        json={
            "messages": _messages(prompt),
            "temperature": 0.3,
            "max_tokens": MAX_TOKENS,
            "chat_template_kwargs": {"enable_thinking": False},  # Qwen3: answer directly
        },
        timeout=LOCAL_LLM_TIMEOUT,
    )
    resp.raise_for_status()
    j = resp.json()
    text = _THINK_RE.sub("", j["choices"][0]["message"].get("content") or "").strip()
    return text, f"llama.cpp:{j.get('model') or 'gguf'}"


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
    """The unredacted baseline was asked for outside its rules (CLAUDE.md hard rule 6)."""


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


_FORWARDED = ("OLLAMA_URL", "OLLAMA_MODEL", "_LAST_OLLAMA", "_get")


class _Forwarding(ModuleType):
    """This module, with the Ollama settings read from and written to the checker's module.

    The lookup runs in privacy_gateway.engine.escalate and reads that module's values. Forwarding
    keeps `llm_providers.OLLAMA_MODEL = ...` (and a test's monkeypatch of it) meaning what it always
    meant, without a second copy that could drift.
    """

    def __getattr__(self, name: str) -> Any:
        if name in _FORWARDED:
            return getattr(_checker, name)
        raise AttributeError(f"module {self.__name__!r} has no attribute {name!r}")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _FORWARDED:
            setattr(_checker, name, value)
        else:
            super().__setattr__(name, value)

    def __delattr__(self, name: str) -> None:
        if name in _FORWARDED:
            raise AttributeError(f"{name} belongs to privacy_gateway.engine.escalate and cannot be deleted here")
        super().__delattr__(name)


sys.modules[__name__].__class__ = _Forwarding
