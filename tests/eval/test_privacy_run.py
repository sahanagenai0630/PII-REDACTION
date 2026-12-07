"""Privacy run: held, blocked and sent letters, and gold values that would leave."""

from __future__ import annotations

import random

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.span import Lang, Source, Span
from eval.privacy_run import run_system
from privacy_gateway.idformats import india


def _rec(doc_id: str, text: str, gold: list[tuple[str, str]]) -> DatasetRecord:
    ents = [
        {"start": text.index(v), "end": text.index(v) + len(v), "type": t, "value": v, "canonical": v} for t, v in gold
    ]
    return DatasetRecord.model_validate(
        {
            "doc_id": doc_id,
            "template_id": "t",
            "split": "dev",
            "lang": "en",
            "doc_type": "complaint",
            "text": text,
            "entities": ents,
            "meta": {"seed": 1, "generator_version": "test", "canary": False},
        }
    )


def _span(text: str, value: str, etype: str) -> Span:
    s = text.index(value)
    return Span(
        start=s,
        end=s + len(value),
        type=etype,
        text=value,
        source=Source.RULE,
        score=0.95,
        lang=Lang.EN,
        validated=None,
    )


def test_counts_held_blocked_sent_and_values_outbound() -> None:
    ifsc = india.generate_ifsc(random.Random(4))
    masked = _rec("d000001", "I am Asha Rao, call 9845012763.", [("NAME", "Asha Rao"), ("PHONE_IN", "9845012763")])
    name_missed = _rec(
        "d000002", "I am Ravi Iyer, call 9845012764.", [("NAME", "Ravi Iyer"), ("PHONE_IN", "9845012764")]
    )
    phone_missed = _rec(
        "d000003", "I am Meena Das, call 9845012765.", [("NAME", "Meena Das"), ("PHONE_IN", "9845012765")]
    )
    ifsc_missed = _rec("d000004", f"I am Joy Sen, branch {ifsc}.", [("NAME", "Joy Sen"), ("IFSC", ifsc)])
    preds = {
        "d000001": [_span(masked.text, "Asha Rao", "NAME"), _span(masked.text, "9845012763", "PHONE_IN")],
        "d000002": [_span(name_missed.text, "9845012764", "PHONE_IN")],
        "d000003": [_span(phone_missed.text, "Meena Das", "NAME")],
        "d000004": [_span(ifsc_missed.text, "Joy Sen", "NAME")],
    }
    out = run_system("X", [masked, name_missed, phone_missed, ifsc_missed], preds)
    # the missed phone is a long digit run: held for review; the missed IFSC is blocked at the boundary
    assert (out.letters, out.held, out.blocked, out.sent) == (4, 1, 1, 2)
    assert out.blocked_types == {"IFSC": 1}
    assert (out.sent_with_leak, out.values_outbound, dict(out.by_type)) == (1, 1, {"NAME": 1})
    assert out.partly_visible == 0  # the one missed name is fully visible, so it is not "partly"


def test_each_occurrence_counts_once_and_short_values_do_not_match_other_text() -> None:
    # The name appears twice; one copy is masked, the other is not: one value reached the LLM, not two.
    # "4521" also appears inside an amount, but the account fragment itself is masked: no leak.
    text = "I am Ravi Iyer, account ending 4521, refund Rs 14521. Regards, Ravi Iyer"
    rec = _rec("d000010", text, [("NAME", "Ravi Iyer"), ("ACCOUNT_NO", "4521")])
    second = text.rindex("Ravi Iyer")
    rec.entities.append(rec.entities[0].model_copy(update={"start": second, "end": second + len("Ravi Iyer")}))
    first_name = _span(text, "Ravi Iyer", "NAME")
    acct = _span(text, "4521", "ACCOUNT_NO")
    out = run_system("X", [rec], {"d000010": [first_name, acct]})
    assert out.sent == 1 and (out.values_outbound, dict(out.by_type)) == (1, {"NAME": 1})
    assert out.partly_visible == 0
