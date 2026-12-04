"""The trust report: one checklist per request, in plain words, shown next to every result.

Each check has a status: pass, warn (looked at, needs attention), fail (stopped the request) or skip
(not applicable, e.g. no AI call for "redact only"). Details carry counts and kinds, never values.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Status = Literal["pass", "warn", "fail", "skip"]

LAYER_NAMES = {
    "rules": "check-digit and cue rules",
    "model": "AI detection model",
    "local_check": "local AI double-check",
    "global_rules": "US and UK formats, partial numbers",
    "custom_terms": "your custom terms",
    "custom_model": "your term descriptions (AI model)",
}


@dataclass
class Check:
    id: str
    label: str
    status: Status
    detail: str


@dataclass
class TrustReport:
    verdict: Literal["sent", "held", "blocked", "not_sent"]
    headline: str
    checks: list[Check] = field(default_factory=list)
    confidence: dict[str, Any] = field(default_factory=dict)
    layers: dict[str, int] = field(default_factory=dict)

    def add(self, id: str, label: str, status: Status, detail: str) -> None:
        self.checks.append(Check(id, label, status, detail))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["counts"] = {s: sum(c.status == s for c in self.checks) for s in ("pass", "warn", "fail", "skip")}
        return d


def confidence_summary(scores: list[float | None], sources: list[str], low: float, high: float) -> dict[str, Any]:
    """Model scores are confidences; rule scores are fixed evidence levels, reported separately."""
    model = [s for s, src in zip(scores, sources) if src == "model" and s is not None]
    return {
        "detections": len(scores),
        "from_rules": sum(src == "rule" for src in sources),
        "from_model": len(model),
        "model_min": round(min(model), 2) if model else None,
        "model_avg": round(sum(model) / len(model), 2) if model else None,
        "uncertain": sum(low <= s < high for s in model),
        "band": [low, high],
    }


def layers_text(counts: dict[str, int]) -> str:
    parts = [f"{LAYER_NAMES.get(k, k)}: {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
    return "; ".join(parts) if parts else "nothing personal found"
