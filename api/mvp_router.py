"""MVP endpoints (/v2). They sit next to the sealed POC endpoints and never change them.

    GET    /v2/info                    tasks, limits, which AI is live, custom-terms version
    GET    /v2/samples                 synthetic global samples (reviews, complaints, emails, a statement)
    GET    /v2/samples/reviews.csv     40 synthetic reviews to try the batch screen
    POST   /v2/analyse                 any content + a task: sentiment | ask | draft_email | summarise |
                                       classify_intent | redact_only. Returns masking, answer, trust report
    GET    /v2/held                    held requests waiting for a person            (restore role)
    POST   /v2/held/{id}               release (optionally after hiding more or showing a detail) or
                                       reject a held request                          (restore role)
    POST   /v2/documents               upload PDF / Word / Excel / CSV / text: masked page by page
    POST   /v2/documents/{id}/ask      a task or a question on a masked document
    GET    /v2/documents/{id}/download masked copy as .txt or .docx
    POST   /v2/batch                   upload a table (or send a list) of texts: sentiment for every row
    GET    /v2/batch/{id}              progress, rows, summary
    GET    /v2/batch/{id}/export       masked results as CSV (never original or restored text)
    GET    /v2/terms                   the client's custom terms
    PUT    /v2/terms                   replace all categories                         (restore role)
    POST   /v2/terms/category          add or update one category                     (restore role)
    DELETE /v2/terms/{name}            delete a category                              (restore role)
    POST   /v2/terms/upload            add terms from a CSV or Excel file             (restore role)
    POST   /v2/terms/test              which custom terms a text would hit (count per category)
    GET    /v2/audit                   restore audit rows: who, when, counts. Never a value (restore role)
    GET    /v2/evals                   MVP evaluation results (docs/results/mvp/)
    GET    /v2/extension.zip           the browser extension (extension/) as a zip to install

Errors use the gateway's one shape and never echo the input. Uploaded files are read in memory only.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api.deps import ApiError, CallerDep
from api.safe_log import safe_log
from mvp import batch as batch_mod
from mvp.documents import DocumentError, pick_text_column, read_document, to_docx_bytes
from privacy_gateway.contracts.entities import EntityType
from mvp.service import REVIEW_TYPES, MvpService, ReviewEdits
from mvp.service import Caller as SvcCaller
from mvp.tasks import MvpTask
from mvp.terms import TermsError, TermStore, parse_terms_table

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "app" / "static" / "mvp_samples.json"
SAMPLE_REVIEWS = ROOT / "data" / "mvp" / "sample_reviews.csv"
EVALS = ROOT / "docs" / "results" / "mvp"
EXTENSION = ROOT / "extension"
MAX_TEXT = 50_000


class AnalyseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT, repr=False)
    task: MvpTask = MvpTask.SENTIMENT
    question: str | None = Field(default=None, max_length=1000, repr=False)
    system: Literal["C", "D"] = "C"
    fast: bool = False  # sentiment by the word-list method instead of the AI
    conversation: str | None = Field(default=None, max_length=64)  # "new" or an earlier request_id


class HideEdit(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    type: EntityType = EntityType.CUSTOM


class ShowEdit(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class ReleaseRequest(BaseModel):
    approve: bool
    hide: list[HideEdit] = Field(default_factory=list, max_length=200)
    show: list[ShowEdit] = Field(default_factory=list, max_length=200)


class AskRequest(BaseModel):
    task: MvpTask = MvpTask.ASK
    question: str | None = Field(default=None, max_length=1000, repr=False)


class FollowUpRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000, repr=False)


class BatchJson(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=batch_mod.MAX_ROWS, repr=False)
    mode: Literal["fast", "ai"] = "fast"


class CategoryBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=80)
    terms: list[str] = Field(default_factory=list, max_length=2000)
    patterns: list[str] = Field(default_factory=list, max_length=50)
    enabled: bool = True


class TermsBody(BaseModel):
    categories: list[CategoryBody] = Field(max_length=100)


class TestBody(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT, repr=False)


def build_mvp_router(
    vault: Any, proxy_describe: Any, store: TermStore | None = None, *, use_model: bool = True
) -> APIRouter:
    router = APIRouter(prefix="/v2")
    audit_rows: list[dict[str, Any]] = []

    def audit(request_id: str, caller: str, n_r: int, n_u: int, n_i: int, n_a: int) -> None:
        audit_rows.append(
            {
                "request_id": request_id,
                "caller": caller,
                "at": time.time(),
                "restored": n_r,
                "unrestored": n_u,
                "invented": n_i,
                "ambiguous": n_a,
            }
        )
        del audit_rows[:-500]

    terms = store or TermStore()
    service = MvpService(vault, terms, audit, use_model=use_model)
    runner = batch_mod.BatchRunner(service)
    router.service = service  # type: ignore[attr-defined]  # for tests
    router.runner = runner  # type: ignore[attr-defined]

    def svc_caller(c: Any) -> SvcCaller:
        return SvcCaller(c.name, c.can_restore)

    def need_restore(c: Any) -> None:
        if not c.can_restore:
            raise ApiError(403, "restore_role_required", "this needs the restore role")

    async def read_upload(file: UploadFile) -> Any:
        data = await file.read()
        try:
            return await asyncio.to_thread(read_document, file.filename or "upload.txt", data)
        except DocumentError as e:
            raise ApiError(422, "unreadable_document", str(e)) from None

    # ------------------------------------------------------------------ info
    @router.get("/info")
    async def info(c: CallerDep) -> dict[str, Any]:
        llm = await proxy_describe()
        return {
            "tasks": [t.value for t in MvpTask],
            "llm": llm,
            "caller": {"name": c.name, "can_restore": c.can_restore},
            "limits": {"text_chars": MAX_TEXT, "batch_rows": batch_mod.MAX_ROWS, "file_mb": 25},
            "terms_version": terms.version,
            "documents": ["pdf", "docx", "xlsx", "csv", "txt"],
        }

    @router.get("/samples")
    async def samples() -> list[dict[str, Any]]:
        return json.loads(SAMPLES.read_text(encoding="utf-8")) if SAMPLES.exists() else []

    # ------------------------------------------------------------------ analyse
    @router.get("/samples/reviews.csv")
    async def sample_reviews() -> Response:
        """40 synthetic reviews for trying the batch screen (scripts/make_mvp_samples.py)."""
        if not SAMPLE_REVIEWS.exists():
            raise ApiError(404, "not_found", "sample file not generated")
        return Response(SAMPLE_REVIEWS.read_bytes(), media_type="text/csv; charset=utf-8")

    @router.post("/analyse")
    async def analyse(req: AnalyseRequest, c: CallerDep) -> dict[str, Any]:
        provider = "stub" if (req.fast and req.task is MvpTask.SENTIMENT) else None
        return await asyncio.to_thread(
            service.analyse,
            req.text,
            req.task,
            svc_caller(c),
            question=req.question,
            system=req.system,
            provider=provider,
            conversation=req.conversation,
        )

    @router.get("/held")
    async def held(c: CallerDep) -> list[dict[str, Any]]:
        need_restore(c)
        return [
            {
                "request_id": p.request_id,
                "task": p.task.value,
                "created": p.created,
                "text": p.text,
                "masked_text": p.masked_text,
                "hold_reasons": p.result.get("hold_reasons"),
                "leftovers": p.result.get("leftovers"),
                "spans": p.result.get("spans"),
            }
            for p in service.pending.held()
        ]

    @router.post("/held/{request_id}")
    async def release(request_id: str, body: ReleaseRequest, c: CallerDep) -> dict[str, Any]:
        need_restore(c)
        if any(h.type not in REVIEW_TYPES for h in body.hide):
            raise ApiError(422, "invalid_request", "hide: this kind of detail cannot be added by a reviewer")
        if any(h.start >= h.end for h in body.hide) or any(s.start >= s.end for s in body.show):
            raise ApiError(422, "invalid_request", "hide/show: start must be before end")
        edits = ReviewEdits(
            hide=[(h.start, h.end, h.type) for h in body.hide], show=[(s.start, s.end) for s in body.show]
        )
        try:
            out = await asyncio.to_thread(service.release, request_id, svc_caller(c), body.approve, edits)
        except KeyError:
            raise ApiError(404, "not_held", "no held request with this id") from None
        safe_log(
            "mvp_review",
            caller=c.name,
            code="approve" if body.approve else "reject",
            n_hidden=len(body.hide),
            n_shown=len(body.show),
        )
        return out

    @router.post("/followup/{request_id}")
    async def follow_up(request_id: str, body: FollowUpRequest, c: CallerDep) -> dict[str, Any]:
        """Ask more about text or a document that was already protected and answered: same placeholders."""
        try:
            return await asyncio.to_thread(service.follow_up, request_id, body.question, svc_caller(c))
        except KeyError:
            raise ApiError(404, "unknown_request", "nothing to follow up with this id (or it expired)") from None

    # ------------------------------------------------------------------ documents
    @router.post("/documents")
    async def upload_document(c: CallerDep, file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
        doc = await read_upload(file)
        return await asyncio.to_thread(service.mask_doc, doc, svc_caller(c))

    @router.post("/documents/{request_id}/ask")
    async def ask_document(request_id: str, body: AskRequest, c: CallerDep) -> dict[str, Any]:
        if body.task is MvpTask.REDACT_ONLY:
            raise ApiError(422, "invalid_request", "task: the document is already masked")
        try:
            return await asyncio.to_thread(
                service.ask_doc, request_id, body.task, svc_caller(c), question=body.question
            )
        except KeyError:
            raise ApiError(404, "unknown_document", "no masked document with this id (or it expired)") from None

    @router.get("/documents/{request_id}/download")
    async def download(request_id: str, c: CallerDep, format: Literal["txt", "docx"] = "txt") -> Response:
        sess = service._docs.get(request_id)
        if sess is None:
            raise ApiError(404, "unknown_document", "no masked document with this id (or it expired)")
        stem = Path(sess.name).stem[:60] or "document"
        if format == "docx":
            data = await asyncio.to_thread(to_docx_bytes, sess.name, sess.pages)
            return Response(
                data,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                headers={"Content-Disposition": f'attachment; filename="{stem}_masked.docx"'},
            )
        body = "\n\n".join(f"--- {p['label']} ---\n{p['masked_text']}" for p in sess.pages)
        return Response(
            body,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_masked.txt"'},
        )

    # ------------------------------------------------------------------ batch
    def _job_view(job: batch_mod.Job, rows: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": job.id,
            "status": job.status,
            "done": job.done,
            "total": job.total,
            "mode": job.mode,
            "summary": batch_mod.summarise(job),
        }
        if rows:
            out["rows"] = job.rows
        return out

    @router.post("/batch")
    async def batch_upload(
        c: CallerDep,
        file: UploadFile = File(...),  # noqa: B008
        mode: Literal["fast", "ai"] = Form("fast"),
        column: int | None = Form(None),
    ) -> dict[str, Any]:
        doc = await read_upload(file)
        if doc.rows is None:
            texts = [s.text for s in doc.segments]
        else:
            col = column if column is not None else pick_text_column(doc.header, doc.rows)
            texts = [r[col] if col < len(r) else "" for r in doc.rows]
        try:
            job = runner.submit(texts, svc_caller(c), mode)
        except ValueError as e:
            raise ApiError(422, "no_rows", str(e)) from None
        return _job_view(job, rows=False)

    @router.post("/batch/texts")
    async def batch_json(body: BatchJson, c: CallerDep) -> dict[str, Any]:
        try:
            job = runner.submit(body.texts, svc_caller(c), body.mode)
        except ValueError as e:
            raise ApiError(422, "no_rows", str(e)) from None
        return _job_view(job, rows=False)

    @router.get("/batch/{job_id}")
    async def batch_status(job_id: str, c: CallerDep) -> dict[str, Any]:
        job = runner.get(job_id)
        if job is None:
            raise ApiError(404, "unknown_job", "no batch job with this id (or it expired)")
        view = _job_view(job)
        if not c.can_restore:
            for r in view["rows"]:
                r.pop("restored_summary", None)
        return view

    @router.post("/batch/{job_id}/cancel")
    async def batch_cancel(job_id: str, c: CallerDep) -> dict[str, Any]:
        job = runner.get(job_id)
        if job is None:
            raise ApiError(404, "unknown_job", "no batch job with this id (or it expired)")
        job.cancel = True
        return {"id": job.id, "status": "cancelling"}

    @router.get("/batch/{job_id}/export")
    async def batch_export(job_id: str, c: CallerDep) -> Response:
        job = runner.get(job_id)
        if job is None:
            raise ApiError(404, "unknown_job", "no batch job with this id (or it expired)")
        return Response(
            batch_mod.export_csv(job),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="sentiment_masked.csv"'},
        )

    # ------------------------------------------------------------------ custom terms
    def _terms_view() -> dict[str, Any]:
        return {"version": terms.version, "categories": [c.to_dict() for c in terms.categories()]}

    @router.get("/terms")
    async def get_terms(c: CallerDep) -> dict[str, Any]:
        return _terms_view()

    @router.put("/terms")
    async def put_terms(body: TermsBody, c: CallerDep) -> dict[str, Any]:
        need_restore(c)
        try:
            terms.replace_all([x.model_dump() for x in body.categories])
        except TermsError as e:
            raise ApiError(422, "invalid_terms", str(e)) from None
        safe_log("mvp_terms", caller=c.name, code="replace")
        return _terms_view()

    @router.post("/terms/category")
    async def upsert_category(body: CategoryBody, c: CallerDep) -> dict[str, Any]:
        need_restore(c)
        try:
            terms.upsert(body.model_dump())
        except TermsError as e:
            raise ApiError(422, "invalid_terms", str(e)) from None
        safe_log("mvp_terms", caller=c.name, code="upsert")
        return _terms_view()

    @router.delete("/terms/{name}")
    async def delete_category(name: str, c: CallerDep) -> dict[str, Any]:
        need_restore(c)
        if not terms.delete(name):
            raise ApiError(404, "unknown_category", "no category with this name")
        safe_log("mvp_terms", caller=c.name, code="delete")
        return _terms_view()

    @router.post("/terms/upload")
    async def upload_terms(c: CallerDep, file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
        need_restore(c)
        doc = await read_upload(file)
        if doc.rows is None:
            raise ApiError(422, "invalid_terms", "upload a CSV or Excel file: category in column 1, term in column 2")
        table = ([doc.header] if doc.header else []) + doc.rows
        added = 0
        try:
            for cat, items in parse_terms_table(table).items():
                added += terms.add_terms(cat, items)
        except TermsError as e:
            raise ApiError(422, "invalid_terms", str(e)) from None
        safe_log("mvp_terms", caller=c.name, code="upload", placeholders=None, n_spans=added)
        return {**_terms_view(), "added": added}

    @router.post("/terms/test")
    async def test_terms(body: TestBody, c: CallerDep) -> dict[str, Any]:
        hits = terms.find(body.text)
        counts: dict[str, int] = {}
        for h in hits:
            counts[h.category] = counts.get(h.category, 0) + 1
        return {"hits": counts, "spans": [{"start": h.start, "end": h.end, "category": h.category} for h in hits]}

    # ------------------------------------------------------------------ audit + evals
    @router.get("/audit")
    async def get_audit(c: CallerDep) -> list[dict[str, Any]]:
        need_restore(c)
        return list(reversed(audit_rows[-200:]))

    @router.get("/evals")
    async def evals() -> dict[str, Any]:
        out: dict[str, Any] = {}
        if EVALS.is_dir():
            for f in sorted(EVALS.glob("*.json")):
                out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        return out

    @router.get("/extension.zip")
    async def extension_zip() -> Response:
        """The browser extension, zipped in memory, to load in Chrome or Edge (no personal data inside)."""
        import io
        import zipfile

        if not EXTENSION.is_dir():
            raise ApiError(404, "not_found", "the extension folder is missing")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(EXTENSION.rglob("*")):
                if f.is_file() and not f.name.startswith("."):
                    z.write(f, Path("privacy-gateway-extension") / f.relative_to(EXTENSION))
        return Response(
            buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="privacy-gateway-extension.zip"'},
        )

    return router
