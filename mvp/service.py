"""One MVP request end to end, with every step recorded in the trust report.

    input checks -> detect (mvp/detect.py) -> mask content and question with one shared numbering
    -> hold decision (pipeline/hold.py) -> final check before sending (guardrails.egress_check)
    -> AI call (pipeline/llm.chat) -> answer checks (format, grounding, invented placeholders,
    made-up personal data, second opinion) -> restore for the restore role only (audited) -> trust report

Fail closed everywhere: a held or blocked request is never sent; an answer that fails its format twice is
"unknown", never guessed; nothing is restored for a caller without the restore role.
Logs (safe_log) carry ids, types, counts and timings only.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable

from api.safe_log import safe_log
from privacy_gateway.contracts.api import RedactedSpan
from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Source, Span
from mvp import guardrails, sentiment
from mvp.detect import MvpDetection, detect_mvp
from mvp.tasks import MAX_TOKENS, SYSTEM, MvpTask, build_prompt, offline_answer
from mvp.terms import TermStore
from mvp.trust import TrustReport, confidence_summary, layers_text
from privacy_gateway.engine import llm
from privacy_gateway.engine.hold import HOLD_HIGH, HOLD_LOW, decide, leftover_scan
from privacy_gateway.engine.tokenise import Scope, redact, restore

PENDING_TTL = 24 * 3600

# What a reviewer may mark as "hide this too" (the review screen offers these in plain words)
REVIEW_TYPES = {
    EntityType.NAME,
    EntityType.ADDRESS,
    EntityType.DOB,
    EntityType.PHONE_INTL,
    EntityType.EMAIL,
    EntityType.ACCOUNT_NO,
    EntityType.CUSTOM,
}


@dataclass
class ReviewEdits:
    """A reviewer's corrections to a held request: extra details to hide, and hidden details to show.

    Offsets are into the original text. `show` names spans exactly as they were found (start, end)."""

    hide: list[tuple[int, int, EntityType]] = field(default_factory=list)
    show: list[tuple[int, int]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.hide or self.show)


def apply_edits(det: MvpDetection, text: str, edits: ReviewEdits) -> MvpDetection:
    """Apply a reviewer's edits to a detection. A hidden detail that overlaps found ones replaces them with
    the union, so nothing found earlier becomes visible by accident. Spans stay sorted, lists stay aligned."""
    shown = set(edits.show)
    rows = [
        (sp, cat, layer)
        for sp, cat, layer in zip(det.spans, det.categories, det.layers, strict=True)
        if (sp.start, sp.end) not in shown
    ]
    lang = Lang(det.lang) if det.lang in {x.value for x in Lang} else Lang.EN
    for start, end, etype in edits.hide:
        if not 0 <= start < end <= len(text):
            continue
        overlapping = [r for r in rows if r[0].start < end and start < r[0].end]
        lo = min([start, *(r[0].start for r in overlapping)])
        hi = max([end, *(r[0].end for r in overlapping)])
        rows = [r for r in rows if r not in overlapping]
        span = Span(start=lo, end=hi, type=etype, text=text[lo:hi], source=Source.RULE, score=1.0, lang=lang)
        rows.append((span, "Added by a reviewer" if etype is EntityType.CUSTOM else None, "reviewer"))
    rows.sort(key=lambda r: r[0].start)
    counts: dict[str, int] = {}
    for _, _, layer in rows:
        counts[layer] = counts.get(layer, 0) + 1
    return MvpDetection(
        spans=[r[0] for r in rows],
        categories=[r[1] for r in rows],
        layers=[r[2] for r in rows],
        layer_counts=counts,
        lang=det.lang,
        ms=det.ms,
        terms_version=det.terms_version,
    )


@dataclass
class Caller:
    name: str
    can_restore: bool


@dataclass
class Pending:
    """A held request waiting for a person. Lives in memory only, 24 hours, never logged."""

    request_id: str
    task: MvpTask
    text: str
    masked_text: str
    masked_question: str | None
    result: dict[str, Any]
    question: str | None = None
    provider: str | None = None
    created: float = field(default_factory=time.time)
    status: str = "held"


class PendingStore:
    def __init__(self) -> None:
        self._items: OrderedDict[str, Pending] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, p: Pending) -> None:
        with self._lock:
            self._purge()
            self._items[p.request_id] = p

    def get(self, rid: str) -> Pending | None:
        with self._lock:
            self._purge()
            return self._items.get(rid)

    def held(self) -> list[Pending]:
        with self._lock:
            self._purge()
            return [p for p in reversed(self._items.values()) if p.status == "held"]

    def _purge(self) -> None:
        cut = time.time() - PENDING_TTL
        for k in [k for k, p in self._items.items() if p.created < cut]:
            del self._items[k]


@dataclass
class DocSession:
    """A masked document kept for follow-up questions. Memory only, 24 hours, like the review queue."""

    request_id: str
    name: str
    text: str
    pages: list[dict[str, Any]]
    scope: Scope


@dataclass
class Chat:
    """Protected text kept for follow-up questions: memory only, 24 hours, like the review queue.
    `turns` holds earlier questions and answers with placeholders only, never real values."""

    text: str
    masked: str
    scope: Scope
    turns: list[tuple[str, str]] = field(default_factory=list)


#: The earlier turns sent with a follow-up question, and how much of each earlier answer.
FOLLOWUP_TURNS = 3
FOLLOWUP_ANSWER_CHARS = 1500

#: How the first request reads in the conversation history (the AI only sees placeholders).
FIRST_ASK: dict[MvpTask, str] = {
    MvpTask.DRAFT_EMAIL: "Draft a reply to the writer.",
    MvpTask.SUMMARISE: "Summarise the content.",
    MvpTask.SENTIMENT: "How does the writer feel?",
    MvpTask.CLASSIFY_INTENT: "What does the writer want?",
}


def _answer_text(out: dict[str, Any]) -> str:
    """The masked answer of a finished request, for the history of later questions."""
    result = out.get("result") or {}
    return str(result.get("summary") or out.get("ai_reply") or "")[:FOLLOWUP_ANSWER_CHARS]


def followup_question(turns: list[tuple[str, str]], question: str) -> str:
    """The new question with the last few turns, so 'make it shorter' or 'and the date?' has context.
    Everything in here is already masked."""
    if not turns:
        return question
    hist = "\n".join(f"They asked: {q}\nYou answered: {a}" for q, a in turns[-FOLLOWUP_TURNS:])
    return (
        f"Earlier in this conversation:\n{hist}\n\nNow they ask: {question}\n"
        "Answer that directly, as a continuation. Do not mention these notes."
    )


class _Expiring(dict):  # type: ignore[type-arg]
    """A small dict whose entries disappear after `ttl` seconds."""

    def __init__(self, ttl: float) -> None:
        super().__init__()
        self.ttl = ttl
        self._at: dict[Any, float] = {}

    def __setitem__(self, k: Any, v: Any) -> None:
        self._purge()
        self._at[k] = time.time()
        super().__setitem__(k, v)

    def get(self, k: Any, default: Any = None) -> Any:
        self._purge()
        return super().get(k, default)

    def _purge(self) -> None:
        cut = time.time() - self.ttl
        for k in [k for k, t in self._at.items() if t < cut]:
            self._at.pop(k, None)
            super().pop(k, None)


AI_WINDOW_CHARS = 18_000


def _select_pages(pages: list[dict[str, Any]], question: str | None) -> tuple[str, list[int]]:
    """Pages that fit the AI's window. With a question: the pages sharing most words with it, in page order."""
    order = list(range(len(pages)))
    if question and sum(len(p["masked_text"]) for p in pages) > AI_WINDOW_CHARS:
        import re as _re

        q = {w for w in _re.findall(r"[a-z]{4,}", question.lower())}
        order.sort(key=lambda i: -len(q & set(_re.findall(r"[a-z]{4,}", pages[i]["masked_text"].lower()))))
    used: list[int] = []
    total = 0
    for i in order:
        n = len(pages[i]["masked_text"]) + len(pages[i]["label"]) + 4
        if used and total + n > AI_WINDOW_CHARS:
            continue
        used.append(i)
        total += n
    used.sort()
    content = "\n\n".join(f"[{pages[i]['label']}]\n{pages[i]['masked_text'][:AI_WINDOW_CHARS]}" for i in used)
    return content, used


AuditFn = Callable[
    [str, str, int, int, int, int], None
]  # request_id, caller, restored, unrestored, invented, ambiguous


class MvpService:
    def __init__(self, vault: Any, store: TermStore, audit: AuditFn | None = None, *, use_model: bool = True) -> None:
        self.vault = vault
        self.use_model = use_model  # False: rules and custom terms only (tests, a no-model deployment)
        self.store = store
        self.pending = PendingStore()
        self.audit = audit or (lambda *a: None)
        self._docs: _Expiring = _Expiring(PENDING_TTL)  # request_id -> DocSession
        self._chats: _Expiring = _Expiring(PENDING_TTL)  # request_id -> Chat (text requests that were answered)
        self._turns: _Expiring = _Expiring(PENDING_TTL)  # request_id -> earlier (question, answer), masked
        self._convos: _Expiring = _Expiring(PENDING_TTL)  # conversation id -> Scope (one chat, one numbering)
        self._convo_lock = threading.Lock()

    # ------------------------------------------------------------------ public
    def analyse(
        self,
        text: str,
        task: MvpTask,
        caller: Caller,
        *,
        question: str | None = None,
        system: str = "C",
        lang: str | None = None,
        use_model: bool | None = None,
        provider: str | None = None,
        force_send: bool = False,
        edits: ReviewEdits | None = None,
        conversation: str | None = None,
    ) -> dict[str, Any]:
        """`conversation` (masking only): "new" starts a chat, an earlier request_id continues it, so a
        person keeps one placeholder across every message and the answer can be put back in one go."""
        t0 = time.perf_counter()
        timings: dict[str, float] = {}
        report = TrustReport(verdict="not_sent", headline="")
        use_model = self.use_model if use_model is None else use_model

        # 1. input
        inp = guardrails.input_checks(text + "\n" + (question or ""))
        if inp.too_long:
            report.verdict, report.headline = "blocked", "Too long for one request: upload it as a document instead."
            report.add(
                "input", "Content accepted", "fail", f"{inp.chars:,} characters; the limit is {guardrails.MAX_CHARS:,}"
            )
            return {"status": "blocked", "trust": report.to_dict()}
        report.add(
            "input",
            "Content checked before anything else",
            "warn" if inp.injection else "pass",
            "Wording that tries to give the AI instructions was found. It is treated as data, never followed, "
            "and the answer is checked."
            if inp.injection
            else f"{inp.chars:,} characters, no instruction-like wording",
        )

        # 2. detect
        td = time.perf_counter()
        det = detect_mvp(text, lang, system=system, store=self.store, use_model=use_model)
        qdet = (
            detect_mvp(question, det.lang, system=system, store=self.store, use_model=use_model) if question else None
        )
        if edits:
            det = apply_edits(det, text, edits)
        timings["detect_ms"] = round((time.perf_counter() - td) * 1000, 1)
        report.layers = dict(det.layer_counts)
        report.add(
            "coverage",
            "Every character scanned",
            "pass",
            f"{len(text):,} characters in {max(1, text.count(chr(10)) + 1):,} lines, start to end"
            + (", plus your question" if question else ""),
        )
        report.add("layers", "What looked for personal details", "pass", layers_text(det.layer_counts))

        # 3. mask, one numbering for content and question
        if conversation and task is MvpTask.REDACT_ONLY:
            with self._convo_lock:
                known = self._convos.get(conversation)
                scope = known if known is not None else Scope()
                red = redact(text, det.spans, scope)
                qred = redact(question, qdet.spans, scope) if question and qdet else None
                request_id = self.vault.put(dict(scope.mapping), conversation if known is not None else None)
                self._convos[request_id] = scope  # also refreshes the 24-hour clock
        else:
            scope = Scope()
            red = redact(text, det.spans, scope)
            qred = redact(question, qdet.spans, scope) if question and qdet else None
            request_id = self.vault.put(dict(scope.mapping))
        spans_out = [
            {
                **RedactedSpan(**s.model_dump(), placeholder=tok).model_dump(mode="json"),
                "category": cat,
                "layer": layer,
            }
            for s, tok, cat, layer in zip(det.spans, red.span_tokens, det.categories, det.layers, strict=True)
        ]
        conf = confidence_summary(
            [s.score for s in det.spans], [s.source.value for s in det.spans], HOLD_LOW, HOLD_HIGH
        )
        report.confidence = conf
        report.add(
            "confidence",
            "How sure the checks are",
            "warn" if conf["uncertain"] else "pass",
            (
                f"{conf['uncertain']} item(s) we are not sure about: hidden anyway, and a person checks before "
                "anything is sent"
                if conf["uncertain"]
                else f"{conf['detections']} found; least sure {_pct(conf['model_min'])}, on average {_pct(conf['model_avg'])}"
                if conf["from_model"]
                else f"{conf['detections']} found, all by exact number and format checks"
            ),
        )

        base: dict[str, Any] = {
            "request_id": request_id,
            "task": task.value,
            "lang": det.lang,
            "masked_text": red.redacted_text,
            "masked_question": qred.redacted_text if qred else None,
            "spans": spans_out,
            "placeholders": len(scope.mapping),
        }

        # 4. hold
        lang_enum = Lang(det.lang) if det.lang in {x.value for x in Lang} else Lang.EN
        hold = decide(det.spans, red.redacted_text, lang_enum)
        leftovers = list(hold.leftovers)
        report.add(
            "leftover",
            "Nothing risky left in the masked text",
            "warn" if hold.leftovers else "pass",
            ("Still visible: " + ", ".join(k.replace("_", " ") for k in hold.leftovers))
            if hold.leftovers
            else "No ID-shaped numbers, emails or title-and-name left",
        )
        base["hold_reasons"] = [r.value for r in hold.reasons]
        base["leftovers"] = leftovers

        if task is MvpTask.REDACT_ONLY:
            report.verdict, report.headline = "not_sent", "Masked. Nothing was sent to any AI."
            report.add("egress", "Final check before sending", "skip", "Nothing to send")
            return self._finish(base, report, "masked", t0, timings)

        if hold.held and not force_send:
            report.verdict = "held"
            report.headline = "Held for a person to check. Nothing was sent to the AI."
            report.add("egress", "Final check before sending", "skip", "Held: not sent")
            out = self._finish(base, report, "held", t0, timings)
            self.pending.put(
                Pending(
                    request_id,
                    task,
                    text,
                    red.redacted_text,
                    qred.redacted_text if qred else None,
                    out,
                    question,
                    provider,
                )
            )
            return out
        if force_send:  # released by a person: recorded even when their edits cleared the reason it was held
            changed = f", hid {len(edits.hide)} more and showed {len(edits.show)}" if edits else ""
            report.add("review", "Released by a person", "pass", f"{caller.name} checked it{changed} and released it")

        # 5-8: final check, AI call, answer checks, restore
        out = self._send_and_check(
            base,
            report,
            t0,
            timings,
            task,
            red.redacted_text,
            qred.redacted_text if qred else None,
            scope.mapping,
            text,
            request_id,
            caller,
            provider,
        )
        if out.get("status") == "done":  # keep it for follow-up questions
            first = qred.redacted_text if qred else FIRST_ASK.get(task, task.value)
            self._chats[request_id] = Chat(text, red.redacted_text, scope)
            self._turns[request_id] = [(first, _answer_text(out))]
        return out

    def _send_and_check(
        self,
        base: dict[str, Any],
        report: TrustReport,
        t0: float,
        timings: dict[str, float],
        task: MvpTask,
        masked_content: str,
        masked_question: str | None,
        mapping: dict[str, str],
        original: str,
        request_id: str,
        caller: Caller,
        provider: str | None,
    ) -> dict[str, Any]:
        # 5. final check
        prompt = build_prompt(task, masked_content, masked_question)
        try:
            guardrails.egress_check(prompt, self.store)
        except guardrails.Blocked as b:
            report.verdict, report.headline = "blocked", "Blocked by the final check. Nothing was sent."
            report.add("egress", "Final check before sending", "fail", "Still visible: " + ", ".join(b.reasons))
            safe_log("mvp_egress_blocked", request_id=uuid.UUID(request_id), n_spans=len(b.reasons))
            return self._finish(base, report, "blocked", t0, timings)
        report.add("egress", "Final check before sending", "pass", "No ID numbers or private terms in what goes out")

        # 6. AI call
        ta = time.perf_counter()
        try:
            reply, used = self._call(task, prompt, masked_content, provider)
        except Exception as e:  # the AI did not answer: report it, never retry with other text
            report.verdict, report.headline = "not_sent", "The AI did not answer. Nothing else was tried."
            report.add("ai", "AI answered", "fail", _ai_error(e))
            safe_log("mvp_llm_error", request_id=uuid.UUID(request_id), code=type(e).__name__.lower())
            return self._finish(base, report, "error", t0, timings)
        timings["ai_ms"] = round((time.perf_counter() - ta) * 1000, 1)
        where = "outside the network" if used.startswith("gemini") else "on this machine"
        report.add("ai", "Sent to the AI: placeholders only", "pass", f"{_ai_name(used)} ({where})")
        base["provider"] = used

        # 7. answer checks
        result: dict[str, Any] | None = None
        if task is MvpTask.SENTIMENT:
            reply, result = self._sentiment_checks(reply, prompt, masked_content, task, provider, report)
        out_r = guardrails.output_checks(reply, mapping, original)
        reply = out_r.cleaned_text
        report.add(
            "made_up",
            "AI added no personal data of its own",
            "warn" if out_r.made_up_types else "pass",
            ("Removed before showing: " + ", ".join(out_r.made_up_types))
            if out_r.made_up_types
            else "No new ID numbers, emails or phone numbers in the answer",
        )
        report.add(
            "placeholders",
            "Placeholders kept intact",
            "warn" if (out_r.invented or out_r.ambiguous) else "pass",
            (f"{len(out_r.invented)} invented, {len(out_r.ambiguous)} without a number: flagged, never filled in")
            if (out_r.invented or out_r.ambiguous)
            else "Every placeholder in the answer is one we sent",
        )
        base["ai_reply"] = reply
        base["result"] = result
        base["flags"] = {"invented": out_r.invented, "ambiguous": out_r.ambiguous, "made_up": out_r.made_up_types}

        # 8. restore
        if caller.can_restore:
            base.update(self._restore_all(request_id, caller, reply, result, mapping))
            report.add(
                "restore",
                "Real values shown to permitted staff only",
                "pass",
                f"{caller.name} has the restore role; this was logged",
            )
        else:
            report.add(
                "restore", "Real values shown to permitted staff only", "pass", "Your role sees placeholders only"
            )
        report.verdict = "sent"
        report.headline = "Sent with placeholders only, and every check on the answer ran."
        if any(c.status == "warn" for c in report.checks):
            report.headline = "Sent with placeholders only. Some checks need a look (see below)."
        return self._finish(base, report, "done", t0, timings)

    # ------------------------------------------------------------------ documents
    def mask_doc(self, doc: Any, caller: Caller, *, system: str = "C", use_model: bool | None = None) -> dict[str, Any]:
        """Mask a whole document page by page with one numbering. Nothing is sent to any AI here."""
        from mvp.documents import mask_document

        use_model = self.use_model if use_model is None else use_model
        t0 = time.perf_counter()
        scope = Scope()
        masked = mask_document(
            doc,
            lambda t: detect_mvp(t, None, system=system, store=self.store, use_model=use_model),
            redact,
            scope,
        )
        request_id = self.vault.put(dict(scope.mapping))
        report = TrustReport(verdict="not_sent", headline="Masked page by page. Nothing was sent to any AI.")
        report.layers = masked["layers"]
        report.add("input", "File read", "pass", f"{doc.kind.upper()}, {len(doc.segments)} page(s) or part(s)")
        report.add(
            "coverage",
            "Every page scanned",
            "pass",
            f"{masked['chars']:,} characters across {len(masked['pages'])} page(s), start to end",
        )
        report.add("layers", "What looked for personal details", "pass", layers_text(masked["layers"]))
        risky = sorted({k for pg in masked["pages"] for k in leftover_scan(pg["masked_text"])})
        report.add(
            "leftover",
            "Nothing risky left in the masked pages",
            "warn" if risky else "pass",
            ("Still visible somewhere: " + ", ".join(k.replace("_", " ") for k in risky))
            if risky
            else "No ID-shaped numbers, emails or title-and-name left on any page",
        )
        for pg, seg in zip(masked["pages"], doc.segments):
            pg["text"] = seg.text
        self._docs[request_id] = DocSession(request_id, doc.name, doc.text, masked["pages"], scope)
        safe_log(
            "mvp_document",
            request_id=uuid.UUID(request_id),
            n_spans=sum(masked["types"].values()),
            ms=masked["ms"],
            chars=masked["chars"],
        )
        return {
            "request_id": request_id,
            "name": doc.name,
            "kind": doc.kind,
            "pages": masked["pages"],
            "types": masked["types"],
            "timings": {"total_ms": round((time.perf_counter() - t0) * 1000, 1), "ms_per_page": masked["ms_per_page"]},
            "trust": report.to_dict(),
            "leftovers": risky,
            "table": {"header": doc.header, "rows": len(doc.rows or [])} if doc.rows is not None else None,
        }

    def ask_doc(
        self,
        request_id: str,
        task: MvpTask,
        caller: Caller,
        *,
        question: str | None = None,
        provider: str | None = None,
    ) -> dict[str, Any]:
        """Run a task on an already-masked document. Long documents: the most relevant pages that fit."""
        sess = self._docs.get(request_id)
        if sess is None:
            raise KeyError(request_id)
        t0 = time.perf_counter()
        timings: dict[str, float] = {}
        report = TrustReport(verdict="not_sent", headline="")
        report.add("coverage", "Whole document masked first", "pass", f"{len(sess.pages)} page(s), already masked")
        qmasked = None
        if question:
            qdet = detect_mvp(question, None, store=self.store, use_model=self.use_model)
            qmasked = redact(question, qdet.spans, sess.scope).redacted_text
            self.vault.put(dict(sess.scope.mapping), request_id)
        content, used = _select_pages(sess.pages, qmasked)
        report.add(
            "window",
            "Pages given to the AI",
            "pass" if len(used) == len(sess.pages) else "warn",
            "All pages"
            if len(used) == len(sess.pages)
            else f"{len(used)} of {len(sess.pages)} pages fit the AI's window: "
            + ", ".join(sess.pages[i]["label"] for i in used[:8])
            + (" ..." if len(used) > 8 else ""),
        )
        risky = sorted({k for i in used for k in leftover_scan(sess.pages[i]["masked_text"])})
        report.add(
            "leftover",
            "Nothing risky left in those pages",
            "warn" if risky else "pass",
            ("Still visible: " + ", ".join(k.replace("_", " ") for k in risky)) if risky else "Clean",
        )
        base: dict[str, Any] = {
            "request_id": request_id,
            "task": task.value,
            "pages_used": [sess.pages[i]["label"] for i in used],
            "masked_question": qmasked,
        }
        if risky and not caller.can_restore:
            report.verdict, report.headline = (
                "held",
                "Held: something risky is still visible. A permitted person must check it.",
            )
            return self._finish(base, report, "held", t0, timings)
        out = self._send_and_check(
            base,
            report,
            t0,
            timings,
            task,
            content,
            qmasked,
            dict(sess.scope.mapping),
            sess.text,
            request_id,
            caller,
            provider,
        )
        if out.get("status") == "done":
            turns = self._turns.get(request_id) or []
            self._turns[request_id] = [*turns, (qmasked or FIRST_ASK.get(task, task.value), _answer_text(out))]
        return out

    def follow_up(
        self, request_id: str, question: str, caller: Caller, *, provider: str | None = None
    ) -> dict[str, Any]:
        """Ask more about something already protected and answered. The question is hidden with the same
        numbering, so [NAME_1] is still the same person; the AI gets the masked content, the last few masked
        turns and the masked question, and the answer goes through every check of a first request."""
        chat = self._chats.get(request_id)
        doc = self._docs.get(request_id) if chat is None else None
        if chat is None and doc is None:
            raise KeyError(request_id)
        t0 = time.perf_counter()
        timings: dict[str, float] = {}
        report = TrustReport(verdict="not_sent", headline="")
        inp = guardrails.input_checks(question)
        if inp.too_long:
            report.verdict, report.headline = "blocked", "The question is too long."
            report.add("input", "Question accepted", "fail", f"{inp.chars:,} characters")
            return {"status": "blocked", "request_id": request_id, "trust": report.to_dict()}
        report.add(
            "input",
            "Question checked before anything else",
            "warn" if inp.injection else "pass",
            "Wording that tries to give the AI instructions: treated as data, never followed"
            if inp.injection
            else "No instruction-like wording",
        )
        scope = chat.scope if chat is not None else doc.scope  # type: ignore[union-attr]
        td = time.perf_counter()
        qdet = detect_mvp(question, None, store=self.store, use_model=self.use_model)
        qmasked = redact(question, qdet.spans, scope).redacted_text
        self.vault.put(dict(scope.mapping), request_id)  # new details in the question can be put back too
        timings["detect_ms"] = round((time.perf_counter() - td) * 1000, 1)
        if chat is not None:
            content, original = chat.masked, chat.text
        else:
            content, used = _select_pages(doc.pages, qmasked)  # type: ignore[union-attr]
            original = doc.text  # type: ignore[union-attr]
        turns: list[tuple[str, str]] = self._turns.get(request_id) or []
        report.add(
            "coverage",
            "Same placeholders as before",
            "pass",
            f"Your question was hidden with the same numbering; {min(len(turns), FOLLOWUP_TURNS)} earlier "
            "turn(s) sent with it, placeholders only",
        )
        risky = sorted(set(leftover_scan(qmasked)))
        report.add(
            "leftover",
            "Nothing risky left in the question",
            "warn" if risky else "pass",
            ("Still visible: " + ", ".join(k.replace("_", " ") for k in risky)) if risky else "Clean",
        )
        base: dict[str, Any] = {"request_id": request_id, "task": MvpTask.ASK.value, "masked_question": qmasked}
        out = self._send_and_check(
            base,
            report,
            t0,
            timings,
            MvpTask.ASK,
            content,
            followup_question(turns, qmasked),
            dict(scope.mapping),
            original,
            request_id,
            caller,
            provider,
        )
        if out.get("status") == "done":
            self._turns[request_id] = [*turns, (qmasked, _answer_text(out))]
        safe_log("mvp_followup", request_id=uuid.UUID(request_id), code=str(out.get("status")), n_spans=len(qdet.spans))
        return out

    def release(
        self, request_id: str, caller: Caller, approve: bool, edits: ReviewEdits | None = None
    ) -> dict[str, Any]:
        """A person releases (or rejects) a held request, optionally after hiding more or showing a detail.
        Only the restore role may (enforced by the router). The final check before sending still runs, so a
        detail shown by mistake that looks like an ID is still stopped."""
        p = self.pending.get(request_id)
        if p is None or p.status != "held":
            raise KeyError(request_id)
        if not approve:
            p.status = "rejected"
            return {"status": "rejected", "request_id": request_id}
        p.status = "released"
        return self.analyse(
            p.text, p.task, caller, question=p.question, force_send=True, provider=p.provider, edits=edits
        )

    # ------------------------------------------------------------------ internals
    def _call(
        self, task: MvpTask, prompt: str, masked: str, provider: str | None, temperature: float = 0.3
    ) -> tuple[str, str]:
        schema = sentiment.SCHEMA if task is MvpTask.SENTIMENT else None
        return llm.chat(
            prompt,
            system=SYSTEM,
            schema=schema,
            max_tokens=MAX_TOKENS.get(task),
            temperature=temperature,
            provider=provider,
            offline=lambda _p: offline_answer(task, masked),
        )

    def _sentiment_checks(
        self, reply: str, prompt: str, masked: str, task: MvpTask, provider: str | None, report: TrustReport
    ) -> tuple[str, dict[str, Any] | None]:
        parsed = sentiment.parse(reply)
        retried = False
        if parsed is None:
            retried = True
            try:
                reply, _ = self._call(task, prompt, masked, provider, temperature=0.0)
                parsed = sentiment.parse(reply)
            except Exception:
                parsed = None
        if parsed is None:
            report.add(
                "format",
                "Answer in the agreed format",
                "fail",
                "Not usable after one retry: shown as unknown, never guessed",
            )
            return reply, {"overall": "unknown", "aspects": [], "signals": [], "dropped": 0, "second_opinion": None}
        report.add(
            "format",
            "Answer in the agreed format",
            "pass",
            "Correct on the second try" if retried else "The answer used only the allowed labels",
        )
        kept, dropped = sentiment.check_grounding(parsed, masked)
        report.add(
            "grounding",
            "Every judgement backed by a quote from the text",
            "warn" if dropped else "pass",
            f"{len(dropped)} judgement(s) quoted words that are not in the text, so they were removed"
            if dropped
            else f"All {len(kept.aspects)} judgement(s) quote the text",
        )
        second = sentiment.baseline(masked)
        clash = sentiment.opposite(kept.overall, second.overall)
        report.add(
            "second_opinion",
            "Second opinion agrees",
            "warn" if clash else "pass",
            f"A simple keyword check says {second.overall}, the AI says {kept.overall}: worth a look"
            if clash
            else f"Keyword check: {second.overall}; AI: {kept.overall}",
        )
        out = kept.model_dump()
        out.update(
            {
                "dropped": len(dropped),
                "dropped_aspects": [a.model_dump() for a in dropped],
                "second_opinion": second.overall,
                "needs_review": clash or bool(dropped),
                "retried": retried,
            }
        )
        return kept.model_dump_json(), out

    def _restore_all(
        self, request_id: str, caller: Caller, reply: str, result: dict[str, Any] | None, mapping: dict[str, str]
    ) -> dict[str, Any]:
        r = restore(reply, mapping)
        self.audit(request_id, caller.name, len(r.restored), len(r.unrestored), len(r.invented), len(r.ambiguous))
        out: dict[str, Any] = {"restored_reply": r.restored_text}
        if result and result.get("aspects") is not None and "summary" in result:
            out["restored_result"] = {
                "summary": restore(result.get("summary", ""), mapping).restored_text,
                "aspects": [
                    {**a, "evidence": restore(a["evidence"], mapping).restored_text} for a in result.get("aspects", [])
                ],
            }
        return out

    def _finish(
        self, base: dict[str, Any], report: TrustReport, status: str, t0: float, timings: dict[str, float]
    ) -> dict[str, Any]:
        timings["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        base.update({"status": status, "trust": report.to_dict(), "timings": timings})
        safe_log(
            "mvp_analyse",
            request_id=uuid.UUID(base["request_id"]) if base.get("request_id") else None,
            task=base.get("task"),
            code=status,
            n_spans=len(base.get("spans") or []),
            ms=timings["total_ms"],
        )
        return base


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{round(x * 100)}%"


def _ai_error(e: Exception) -> str:
    """Why the AI did not answer, in plain words (the exception name goes to the log only)."""
    name = type(e).__name__.lower()
    if "timeout" in name:
        return "It took too long to answer, so the request was stopped"
    if "connect" in name:
        return "The AI could not be reached"
    if "syntheticonly" in name:
        return "The outside AI is only allowed with synthetic data"
    return "The AI returned an error"


def _ai_name(used: str) -> str:
    """The AI in plain words for the checklist; the exact model stays in the "provider" field."""
    if used.startswith("stub"):
        return "Offline answer, no AI running"
    if used.startswith("gemini"):
        return "Gemini"
    return "Local AI"


def new_id() -> str:
    return str(uuid.uuid4())
