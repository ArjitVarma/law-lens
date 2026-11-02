import json
import os
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import config
from .cache import Cache, sha256_bytes
from .calendar_export import build_ics, key_dates
from .extractor import Clause, ExtractionError, process_document
from .facts import extract_facts
from .llm import LLMError, get_llm
from .qa import answer_question, explain_clause
from .retrieval import HybridRetriever, delete_all_vectors, delete_vectors
from .risk import analyse_risks
from .summary import build_summary

log = logging.getLogger("clauseguard")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

_cache = None
_retrievers: dict[str, HybridRetriever] = {}
_doc_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_health = {"checked_at": 0.0, "value": None}


def get_cache() -> Cache:
    global _cache
    if _cache is None:
        config.ensure_dirs()
        _cache = Cache(config.DB_PATH)
    return _cache


def reset_state() -> None:
    global _cache
    _cache = None
    _retrievers.clear()
    _health["checked_at"] = 0.0
    _health["value"] = None


def check_health(force: bool = False) -> dict:
    now = time.time()
    if not force and _health["value"] is not None and now - _health["checked_at"] < 10:
        return _health["value"]
    value = get_llm().health()
    value["ok"] = bool(value["ollama_running"] and value["llm_available"] and value["embed_available"])
    _health.update(checked_at=now, value=value)
    return value


def _banner(h: dict) -> None:
    line = "=" * 70
    if h["ok"]:
        log.info("%s\nLaw Lens ready. Ollama OK at %s | LLM: %s | Embeddings: %s\n%s",
                 line, h["host"], h["llm_model"], h["embed_model"], line)
    else:
        log.error("%s\nCLAUSEGUARD HEALTH CHECK FAILED\n%s\nThe app will start, but AI features stay off "
                  "until this is fixed (facts and rule-based risk flags still work).\n%s",
                  line, h.get("error"), line)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    h = check_health(force=True)
    _banner(h)
    if h["ok"]:
        threading.Thread(target=get_llm().warmup, daemon=True).start()
    elif os.getenv("CLAUSEGUARD_STRICT") == "1":
        raise SystemExit(1)
    yield


app = FastAPI(title="Law Lens API", version="1.0.0", lifespan=lifespan)


def _doc_lock(doc_id: str) -> threading.Lock:
    with _locks_guard:
        return _doc_locks.setdefault(doc_id, threading.Lock())


def _load_doc(doc_id: str) -> tuple[dict, list[Clause]]:
    doc = get_cache().get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found. Please upload it again.")
    return doc, [Clause.from_dict(c) for c in doc["clauses"]]


def _model_key() -> str:
    return f"{config.LLM_MODEL}|{config.EMBED_MODEL}|v{config.ANALYSIS_VERSION}"


def _get_facts(doc_id: str, clauses) -> dict:
    cache = get_cache()
    facts = cache.get_result(doc_id, "facts", f"code|v{config.ANALYSIS_VERSION}")
    if facts is None:
        facts = extract_facts(clauses)
        cache.set_result(doc_id, "facts", f"code|v{config.ANALYSIS_VERSION}", facts)
    return facts


def _get_retriever(doc_id: str, clauses) -> HybridRetriever:
    r = _retrievers.get(doc_id)
    if r is not None and (r.collection is not None or not check_health()["embed_available"]):
        return r
    llm = get_llm()
    embed_fn = llm.embed if check_health()["embed_available"] else None
    r = HybridRetriever(doc_id, clauses, embed_fn=embed_fn)
    if r.embedding_error:
        log.warning("Embedding search disabled for %s: %s", doc_id[:12], r.embedding_error)
    _retrievers[doc_id] = r
    return r


def _clause_payload(clauses) -> list[dict]:
    return [{"label": c.label, "title": c.title, "heading": c.heading, "text": c.text, "level": c.level}
            for c in clauses]


@app.get("/health")
def health():
    h = check_health(force=True)
    return {**h, "disclaimer": config.DISCLAIMER, "ram_gb": round(config.total_ram_gb(), 1)}


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "agreement.txt").name
    ext = Path(name).suffix.lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Please upload a PDF, DOCX or TXT file.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File is larger than {config.MAX_UPLOAD_MB} MB.")
    doc_id = sha256_bytes(data)
    cache = get_cache()
    existing = cache.get_document(doc_id)
    if existing:
        return {"doc_id": doc_id, "filename": existing["filename"], "clauses": len(existing["clauses"]),
                "cached": True, "analysis_cached": cache.get_result(doc_id, "analysis", _model_key()) is not None}
    try:
        text, clauses = process_document(name, data)
    except ExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    cache.save_document(doc_id, name, text, [c.to_dict() for c in clauses])
    return {"doc_id": doc_id, "filename": name, "clauses": len(clauses), "cached": False, "analysis_cached": False}


@app.get("/documents")
def documents():
    return get_cache().list_documents()


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    with _doc_lock(doc_id):
        found = get_cache().delete_document(doc_id)
        _retrievers.pop(doc_id, None)
        delete_vectors(doc_id)
    if not found:
        raise HTTPException(status_code=404, detail="That agreement was already removed.")
    return {"deleted": doc_id}


@app.delete("/documents")
def clear_documents():
    count = get_cache().clear_all()
    _retrievers.clear()
    delete_all_vectors()
    return {"deleted": count}


@app.get("/clauses/{doc_id}")
def clauses(doc_id: str):
    _, cl = _load_doc(doc_id)
    return _clause_payload(cl)


@app.get("/analysis/{doc_id}")
def analysis(doc_id: str, refresh: bool = Query(False)):
    doc, cl = _load_doc(doc_id)
    cache = get_cache()
    with _doc_lock(doc_id):
        if not refresh:
            cached = cache.get_result(doc_id, "analysis", _model_key())
            if cached is not None:
                return {**cached, "cached": True}
        started = time.time()
        facts = _get_facts(doc_id, cl)
        h = check_health()
        llm = get_llm() if h["ollama_running"] and h["llm_available"] else None
        summary = build_summary(cl, facts, llm)
        risks = analyse_risks(cl, llm)
        retriever = _get_retriever(doc_id, cl)
        result = {
            "doc_id": doc_id,
            "filename": doc["filename"],
            "summary": summary,
            "risks": risks,
            "clauses": _clause_payload(cl),
            "key_dates": key_dates(facts, doc["filename"]),
            "llm_used": llm is not None,
            "hybrid_search": retriever.collection is not None,
            "model": config.LLM_MODEL if llm else None,
            "seconds": round(time.time() - started, 2),
            "disclaimer": config.DISCLAIMER,
        }
        if llm is not None and not risks["llm_errors"] and "llm_error" not in summary:
            cache.set_result(doc_id, "analysis", _model_key(), result)
        return {**result, "cached": False}


class AskRequest(BaseModel):
    doc_id: str
    question: str = Field(min_length=2, max_length=1000)
    history: list[dict] = Field(default_factory=list)


@app.post("/ask")
def ask(req: AskRequest):
    _, cl = _load_doc(req.doc_id)
    h = check_health()
    if not (h["ollama_running"] and h["llm_available"]):
        raise HTTPException(status_code=503, detail=h.get("error") or "The local AI model is not available.")
    retriever = _get_retriever(req.doc_id, cl)
    llm = get_llm()
    embed_fn = llm.embed if retriever.collection is not None else None

    def stream():
        try:
            for event in answer_question(req.question, retriever, llm, req.history, embed_fn=embed_fn):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except Exception as exc:
            log.exception("Q&A failed")
            yield json.dumps({"type": "error", "message": f"Something went wrong: {exc}"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


class ExplainRequest(BaseModel):
    doc_id: str
    clause: str


@app.post("/explain")
def explain(req: ExplainRequest):
    _, cl = _load_doc(req.doc_id)
    clause = next((c for c in cl if c.label == req.clause), None)
    if clause is None:
        raise HTTPException(status_code=404, detail=f"Clause {req.clause} not found.")
    cache = get_cache()
    kind = f"explain:{clause.label}"
    cached = cache.get_result(req.doc_id, kind, _model_key())
    if cached:
        return {**cached, "cached": True}
    h = check_health()
    if not (h["ollama_running"] and h["llm_available"]):
        raise HTTPException(status_code=503, detail=h.get("error") or "The local AI model is not available.")
    try:
        result = explain_clause(clause, get_llm())
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    result["clause_text"] = clause.text
    cache.set_result(req.doc_id, kind, _model_key(), result)
    return {**result, "cached": False}


@app.get("/key-dates/{doc_id}")
def get_key_dates(doc_id: str):
    doc, cl = _load_doc(doc_id)
    return key_dates(_get_facts(doc_id, cl), doc["filename"])


@app.get("/export-dates/{doc_id}")
def export_dates(doc_id: str):
    doc, cl = _load_doc(doc_id)
    events = key_dates(_get_facts(doc_id, cl), doc["filename"])
    if not events:
        raise HTTPException(status_code=404, detail="No dates were found in this agreement.")
    ics = build_ics(events, Path(doc["filename"]).stem, doc_id)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in Path(doc["filename"]).stem)
    return Response(content=ics, media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_dates.ics"'})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=config.BACKEND_HOST, port=config.BACKEND_PORT)
