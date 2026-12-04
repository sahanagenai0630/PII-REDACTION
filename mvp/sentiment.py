"""Sentiment analysis on masked text: the answer format, its checks, and a word-list baseline.

The AI must answer in SentimentResult's shape (Ollama and llama.cpp enforce the JSON schema while
generating). Then, before anyone sees the result:

- format check: valid JSON, allowed labels only, sizes capped. Invalid -> one retry, then "unknown"
  (never a guessed result);
- grounding check: every judgement quotes its evidence, and the quote must be found in the text the AI
  was given. A judgement whose quote is not there is dropped and counted (hallucination control);
- second opinion: the word-list baseline below scores the same text. If it says the opposite
  (positive vs negative), the result is flagged for a human look.

The word-list baseline is also the "simpler method" the AI is compared against in eval/mvp_sentiment.py,
and the answer when no LLM is running.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

Overall = Literal["positive", "neutral", "negative", "mixed"]
Polarity = Literal["positive", "neutral", "negative"]
AspectName = Literal[
    "staff", "product", "price", "delivery", "service", "billing", "app_or_website", "branch_or_store", "other"
]
Signal = Literal[
    "refund_request",
    "churn_risk",
    "escalation_threat",
    "legal_threat",
    "repeat_issue",
    "fraud_concern",
    "staff_complaint",
    "praise",
]
ASPECTS: tuple[str, ...] = AspectName.__args__  # type: ignore[attr-defined]
SIGNALS: tuple[str, ...] = Signal.__args__  # type: ignore[attr-defined]


class Aspect(BaseModel):
    aspect: AspectName
    sentiment: Polarity
    evidence: str = Field(max_length=300)


class SentimentResult(BaseModel):
    overall: Overall
    confidence: float = Field(ge=0.0, le=1.0)
    aspects: list[Aspect] = Field(default_factory=list, max_length=8)
    urgency: Literal["low", "medium", "high"]
    signals: list[Signal] = Field(default_factory=list, max_length=8)
    summary: str = Field(max_length=400)


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "overall": {"type": "string", "enum": ["positive", "neutral", "negative", "mixed"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "aspects": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "aspect": {"type": "string", "enum": list(ASPECTS)},
                    "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative"]},
                    "evidence": {"type": "string"},
                },
                "required": ["aspect", "sentiment", "evidence"],
            },
        },
        "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
        "signals": {"type": "array", "items": {"type": "string", "enum": list(SIGNALS)}},
        "summary": {"type": "string"},
    },
    "required": ["overall", "confidence", "aspects", "urgency", "signals", "summary"],
}

INSTRUCTION = (
    "Analyse the sentiment of the customer's text below for a customer-experience team.\n"
    "Return JSON only, with these fields:\n"
    "- overall: positive, neutral, negative or mixed\n"
    "- confidence: 0 to 1, how sure you are\n"
    "- aspects: what the customer feels about each topic they mention. aspect is one of "
    + ", ".join(ASPECTS)
    + "; sentiment is positive, neutral or negative; evidence is a short phrase COPIED WORD FOR WORD from the "
    "text that shows it\n"
    "- urgency: low, medium or high (high = wants action now, threatens to leave, complain or go legal)\n"
    "- signals: any of " + ", ".join(SIGNALS) + "\n"
    "- summary: one sentence, keeping placeholders such as [NAME_1] exactly as written\n"
    "Only describe what the text says. If the text does not mention something, leave it out."
)


# ---------------------------------------------------------------- parsing and checks
def parse(reply: str) -> SentimentResult | None:
    """The AI's reply -> a valid result, or None. Tolerates code fences and text around the JSON."""
    s = reply.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    if not s.startswith("{"):
        m = re.search(r"\{.*\}", s, re.S)
        if not m:
            return None
        s = m.group(0)
    try:
        data = json.loads(s)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    # tolerate the most common slips without accepting anything outside the allowed labels
    if isinstance(data.get("signals"), list):
        data["signals"] = [x for x in data["signals"] if x in SIGNALS][:8]
    if isinstance(data.get("aspects"), list):
        data["aspects"] = data["aspects"][:8]
    if isinstance(data.get("summary"), str):
        data["summary"] = data["summary"][:400]
    try:
        return SentimentResult.model_validate(data)
    except ValidationError:
        return None


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[^\w\[\]' ]+", " ", s)
    return " ".join(s.split())


def grounded(evidence: str, source_text: str) -> bool:
    """True when the quoted evidence is in the text the AI was given (whitespace, case, punctuation ignored).

    A quote of 3+ words also counts when at least 80% of its words appear, in order, in one stretch of the
    text, because small models often drop a word when quoting. Anything shorter must match exactly.
    """
    ev, src = _norm(evidence), _norm(source_text)
    if not ev:
        return False
    if ev in src:
        return True
    words = ev.split()
    if len(words) < 3:
        return False
    src_words = src.split()
    need = max(2, int(len(words) * 0.8 + 0.999))
    for i in range(len(src_words)):
        j = k = 0
        while i + j < len(src_words) and k < len(words) and j < len(words) + 3:
            if src_words[i + j] == words[k]:
                k += 1
            j += 1
        if k >= need:
            return True
    return False


def check_grounding(result: SentimentResult, source_text: str) -> tuple[SentimentResult, list[Aspect]]:
    """Keep judgements whose evidence is in the text; return (kept result, dropped judgements)."""
    kept = [a for a in result.aspects if grounded(a.evidence, source_text)]
    dropped = [a for a in result.aspects if not grounded(a.evidence, source_text)]
    return result.model_copy(update={"aspects": kept}), dropped


# ---------------------------------------------------------------- word-list baseline
POS = {
    "good",
    "great",
    "excellent",
    "amazing",
    "helpful",
    "friendly",
    "quick",
    "fast",
    "polite",
    "happy",
    "pleased",
    "love",
    "loved",
    "thank",
    "thanks",
    "grateful",
    "recommend",
    "smooth",
    "easy",
    "perfect",
    "wonderful",
    "satisfied",
    "appreciate",
    "professional",
    "kind",
    "resolved",
    "efficient",
    "brilliant",
    "fantastic",
}
NEG = {
    "bad",
    "poor",
    "terrible",
    "awful",
    "rude",
    "slow",
    "late",
    "delayed",
    "broken",
    "damaged",
    "faulty",
    "wrong",
    "angry",
    "upset",
    "disappointed",
    "disappointing",
    "frustrated",
    "frustrating",
    "unacceptable",
    "worst",
    "never",
    "refused",
    "ignored",
    "overcharged",
    "charged",
    "complaint",
    "complain",
    "useless",
    "unhelpful",
    "lost",
    "missing",
    "failed",
    "fail",
    "error",
    "scam",
    "fraud",
    "unauthorised",
    "unauthorized",
    "dirty",
    "cold",
    "waiting",
    "waited",
    "hung",
    "cancel",
    "cancelled",
    "nightmare",
    "horrible",
    "ridiculous",
    "mess",
}
NEGATORS = {"not", "no", "never", "n't", "hardly", "without"}
ASPECT_WORDS: dict[str, tuple[str, ...]] = {
    "staff": (
        "staff",
        "agent",
        "employee",
        "cashier",
        "manager",
        "assistant",
        "advisor",
        "representative",
        "he ",
        "she ",
    ),
    "product": ("product", "item", "blender", "phone", "laptop", "device", "quality", "machine", "order"),
    "price": ("price", "cost", "expensive", "cheap", "fee", "$", "£", "€", "overcharged"),
    "delivery": ("delivery", "delivered", "shipping", "courier", "arrived", "parcel", "package"),
    "service": ("service", "support", "helpline", "call centre", "call center", "response", "waited", "waiting"),
    "billing": ("bill", "billing", "invoice", "charge", "charged", "refund", "payment", "statement", "card"),
    "app_or_website": ("app", "website", "online", "login", "portal"),
    "branch_or_store": ("branch", "store", "shop", "counter", "outlet"),
}
URGENT = re.compile(
    r"immediately|right now|urgent|asap|lawyer|legal action|court|ombudsman|regulator|close my account|"
    r"cancel my|switch(?:ing)? to|never (?:again|use)|last time|social media|report you|"
    r"(?:now|today) or (?:i|we)|i(?:'ll| will) (?:leave|go elsewhere|switch|close)|take my (?:business|money)",
    re.I,
)
SIGNAL_CUES: dict[str, re.Pattern[str]] = {  # whole words only: "sue" must not match "issue"
    "refund_request": re.compile(r"\b(?:refund|money back|reimburse)", re.I),
    "churn_risk": re.compile(
        r"\b(?:close my account|cancel my|switch(?:ing)? to|never (?:again|use|shop)|take my (?:business|money)|"
        r"i(?:'ll| will| am going to|'m going to) (?:leave|go elsewhere|move|switch)|go(?:ing)? elsewhere|"
        r"find another (?:bank|insurer|provider|company))\b",
        re.I,
    ),
    "escalation_threat": re.compile(
        r"\b(?:ombudsman|regulator|escalate|social media|report you|(?:speak|talk) to (?:a|the|your) manager|"
        r"complain to (?:the|your) manager)\b",
        re.I,
    ),
    "legal_threat": re.compile(r"\b(?:lawyer|solicitor|attorney|legal action|court|sue|suing)\b", re.I),
    "repeat_issue": re.compile(
        r"\b(?:again|second time|third time|still not|yet again|keeps? happening|still waiting)\b", re.I
    ),
    "fraud_concern": re.compile(r"\b(?:fraud|scam|unauthori[sz]ed|did not make|didn't make|stolen)\b", re.I),
    "staff_complaint": re.compile(
        r"\b(?:staff|agent|employee|cashier|manager|advisor)\b[^.]{0,60}\b(?:rude|unhelpful|ignored|refused|shouted)",
        re.I,
    ),
    "praise": re.compile(r"\b(?:thank you|excellent|great service|well done|recommend)", re.I),
}


def _sentence_scores(text: str) -> list[tuple[str, int]]:
    out = []
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
        words = re.findall(r"[a-z']+|n't", sent.lower())
        score = 0
        for i, w in enumerate(words):
            sign = 1 if w in POS else -1 if w in NEG else 0
            if sign and any(x in NEGATORS for x in words[max(0, i - 3) : i]):
                sign = -sign
            score += sign
        if sent.strip():
            out.append((sent.strip(), score))
    return out


def baseline(text: str) -> SentimentResult:
    """Word lists and cue patterns only. Deterministic, instant, no AI."""
    sents = _sentence_scores(text)
    pos = sum(s for _, s in sents if s > 0)
    neg = -sum(s for _, s in sents if s < 0)
    if pos == 0 and neg == 0:
        overall: str = "neutral"
    elif pos and neg and min(pos, neg) / max(pos, neg) >= 0.5:
        overall = "mixed"
    else:
        overall = "positive" if pos > neg else "negative"
    aspects: list[Aspect] = []
    seen: set[str] = set()
    for sent, score in sents:
        low = sent.lower()
        for name, words in ASPECT_WORDS.items():
            if name in seen or not any(w in low for w in words):
                continue
            pol = "positive" if score > 0 else "negative" if score < 0 else "neutral"
            if pol == "neutral":
                continue
            aspects.append(Aspect(aspect=name, sentiment=pol, evidence=sent[:200]))  # type: ignore[arg-type]
            seen.add(name)
    signals = [k for k, rx in SIGNAL_CUES.items() if rx.search(text)]
    urgency = "high" if URGENT.search(text) else "medium" if overall in ("negative", "mixed") else "low"
    total = pos + neg
    conf = 0.5 if total == 0 else min(0.9, 0.5 + 0.1 * total)
    first = sents[0][0][:160] if sents else ""
    return SentimentResult(
        overall=overall,  # type: ignore[arg-type]
        confidence=round(conf, 2),
        aspects=aspects[:8],
        urgency=urgency,  # type: ignore[arg-type]
        signals=signals,  # type: ignore[arg-type]
        summary=f"Word-list estimate: {overall}. {first}",
    )


def opposite(a: str, b: str) -> bool:
    return {a, b} == {"positive", "negative"}
