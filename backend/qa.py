import math
import re
from typing import Callable, Iterator

from . import config
from .llm import LLMError
from .retrieval import stem, tokenize

NOT_FOUND_TOKEN = "NOT_FOUND"
NOT_FOUND_MESSAGE = "I couldn't find this in the agreement."

QA_SYSTEM = (
    "You answer questions about ONE agreement for an ordinary person. Follow these rules strictly:\n"
    "1. Use ONLY the clauses given below. Never use outside knowledge or guess.\n"
    "2. After every sentence that states a fact, add its source in square brackets using the exact clause "
    "label given, for example [Clause 3.1]. Every sentence must have a citation.\n"
    "3. Copy numbers, amounts, dates and periods exactly as written in the clause.\n"
    f"4. If the clauses do not answer the question, reply with exactly: {NOT_FOUND_TOKEN}\n"
    "5. Use simple English and keep the answer short (at most 5 sentences).\n"
    "6. Do not give legal advice. You may explain what a clause means."
)

EXPLAIN_SYSTEM = (
    "You explain one clause of an agreement to an ordinary person in India who is not a lawyer. "
    "Use very simple English. Only describe what this clause says; do not invent facts that are not in it "
    "and do not give legal advice."
)

EXPLAIN_SCHEMA = {
    "type": "object",
    "properties": {
        "plain_explanation": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "watch_out": {"type": "string"},
    },
    "required": ["plain_explanation", "key_points", "watch_out"],
}


def format_clause_for_prompt(clause) -> str:
    head = clause.heading or clause.title
    label = clause.label if clause.label.startswith("P") or clause.label == "Preamble" else f"Clause {clause.label}"
    text = clause.body[: config.MAX_CLAUSE_CHARS_IN_PROMPT]
    return f"[{label}]" + (f" ({head})" if head and head != text else "") + f"\n{text}"


def build_qa_prompt(question: str, clauses, history: list[dict] | None = None) -> str:
    parts = ["Clauses from the agreement:", ""]
    for c in clauses:
        parts.append(format_clause_for_prompt(c))
        parts.append("")
    if history:
        parts.append("Earlier conversation (for context only):")
        for turn in history[-2:]:
            parts.append(f"Q: {turn.get('q', '')}")
            parts.append(f"A: {turn.get('a', '')}")
        parts.append("")
    parts.append(f"Question: {question}")
    parts.append("Answer (with [Clause X] citations, or NOT_FOUND):")
    return "\n".join(parts)


BRACKET_RE = re.compile(r"\[([^\[\]]{1,80})\]")
LABEL_TOKEN_RE = re.compile(r"(?i)\b(preamble|p\d{1,3}|\d{1,3}(?:\.\d{1,3})*(?:-\d+)?)\b")
BARE_RE = re.compile(r"(?i)\b(?:clause|section|para(?:graph)?|article)s?\s+(\d{1,3}(?:\.\d{1,3})*)")
KEYWORD_RE = re.compile(r"(?i)^\s*(?:clauses?|sections?|cl\.?|paras?|paragraphs?|articles?)?\s*")


def _norm_label(tok: str) -> str:
    if tok.lower() == "preamble":
        return "Preamble"
    if tok[0] in "pP":
        return "P" + tok[1:]
    return tok


def parse_citations(text: str) -> list[str]:
    found = []
    for m in BRACKET_RE.finditer(text):
        inner = m.group(1)
        if not re.search(r"(?i)clause|section|para|article|preamble|^\s*p?\d", inner):
            continue
        inner = KEYWORD_RE.sub("", inner, count=1)
        for tok in LABEL_TOKEN_RE.findall(inner):
            found.append(_norm_label(tok))
    for m in BARE_RE.finditer(BRACKET_RE.sub(" ", text)):
        found.append(m.group(1))
    out = []
    for f in found:
        if f not in out:
            out.append(f)
    return out


def strip_citations(text: str) -> str:
    text = BRACKET_RE.sub(lambda m: "" if parse_citations(m.group(0)) else m.group(0), text)
    return re.sub(r"\s+([.,;])", r"\1", re.sub(r"[ \t]{2,}", " ", text)).strip()


NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
GENERIC = {stem(w) for w in ("clause", "section", "agreement", "per", "shall", "say", "state", "mention",
                             "according", "under", "party", "parties")}


def numbers_in(text: str) -> set[str]:
    out = set()
    for raw in NUM_RE.findall(text):
        n = raw.replace(",", "").rstrip(".")
        if not n:
            continue
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return out


def split_sentences(text: str) -> list[str]:
    protected = re.sub(r"\b(Rs|No|Mr|Mrs|Ms|Dr|Ltd|Pvt|Smt|viz|e\.g|i\.e)\.", lambda m: m.group(1) + "<DOT>", text)
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    parts = re.split(r"(?<=[.!?])\s+|\n+", protected)
    return [p.replace("<DOT>", ".").strip() for p in parts if p and p.strip()]


def overlap_score(claim: str, clause_text: str) -> float:
    claim_tokens = {t for t in tokenize(claim) if t not in GENERIC and not t.replace(".", "").isdigit()}
    if not claim_tokens:
        return 1.0
    clause_tokens = set(tokenize(clause_text, expand=True))
    return len(claim_tokens & clause_tokens) / len(claim_tokens)


def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def verify_answer(answer: str, clauses_by_label: dict, embed_fn: Callable | None = None,
                  min_overlap: float = 0.4, min_cosine: float = 0.72) -> dict:
    raw = (answer or "").strip()
    base = {"original": raw, "citations": [], "removed": [], "invalid_citations": []}
    if not raw or NOT_FOUND_TOKEN in raw.upper().replace(" ", "_") or "couldn't find" in raw.lower():
        return {**base, "status": "not_found", "answer": NOT_FOUND_MESSAGE, "reason": "model_not_found"}

    all_cited = parse_citations(raw)
    valid = [c for c in all_cited if c in clauses_by_label]
    invalid = [c for c in all_cited if c not in clauses_by_label]
    base["invalid_citations"] = invalid
    if not valid:
        reason = "cited_clause_missing" if invalid else "no_citation"
        return {**base, "status": "not_found", "answer": NOT_FOUND_MESSAGE, "reason": reason}

    sentences = split_sentences(raw)
    claims = []
    last_cites = []
    for idx, s in enumerate(sentences):
        cites = [c for c in parse_citations(s) if c in clauses_by_label]
        bad = [c for c in parse_citations(s) if c not in clauses_by_label]
        claims.append({"text": s, "cites": cites, "bad": bad})
    for i in range(len(claims) - 1, -1, -1):
        if claims[i]["cites"]:
            last_cites = claims[i]["cites"]
        elif last_cites:
            claims[i]["cites"] = last_cites
    for c in claims:
        if not c["cites"]:
            c["cites"] = valid

    support = {label: 0.0 for label in valid}
    kept, removed = [], []
    for c in claims:
        body = strip_citations(c["text"])
        if len(tokenize(body)) < 2 and not numbers_in(body):
            kept.append(c["text"])
            continue
        cited_text = " ".join(clauses_by_label[l].search_text() for l in c["cites"])
        nums_ok = numbers_in(body) <= numbers_in(cited_text) | _word_number_values(cited_text)
        score = max(overlap_score(body, clauses_by_label[l].search_text()) for l in c["cites"])
        score = max(score, overlap_score(body, cited_text))
        ok = score >= min_overlap
        if not ok and embed_fn is not None:
            try:
                vecs = embed_fn([body] + [clauses_by_label[l].search_text() for l in c["cites"]], "document")
                ok = max(_cosine(vecs[0], v) for v in vecs[1:]) >= min_cosine
            except Exception:
                ok = False
        if ok and nums_ok and not c["bad"]:
            kept.append(c["text"])
            for l in c["cites"]:
                support[l] = max(support[l], score)
        else:
            removed.append({"sentence": c["text"], "overlap": round(score, 2), "numbers_ok": nums_ok,
                            "bad_citations": c["bad"]})

    supported_labels = [l for l in valid if support[l] > 0]
    citations = [{"label": l, "exists": True, "supported": l in supported_labels, "score": round(support[l], 2)}
                 for l in valid] + [{"label": l, "exists": False, "supported": False, "score": 0.0} for l in invalid]
    base["citations"] = citations
    base["removed"] = removed

    substantive_kept = [k for k in kept if parse_citations(k) or len(tokenize(strip_citations(k))) >= 2]
    if not supported_labels or not substantive_kept:
        return {**base, "status": "not_found", "answer": NOT_FOUND_MESSAGE, "reason": "unsupported"}
    answer_text = " ".join(kept)
    if removed or invalid:
        return {**base, "status": "partial", "answer": answer_text,
                "reason": "some sentences could not be matched to the cited clauses and were removed"}
    return {**base, "status": "verified", "answer": answer_text, "reason": "all sentences supported"}


def _word_number_values(text: str) -> set[str]:
    from .facts import MONEY_WORDS, words_to_number

    out = set()
    for m in MONEY_WORDS.finditer(text):
        v = words_to_number(m.group(1))
        if v:
            out.add(str(v))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?)", text, re.I):
        mult = 100_000 if m.group(2).lower().startswith("la") else 10_000_000
        out.add(str(int(float(m.group(1)) * mult)))
    return out


def answer_question(question: str, retriever, llm, history: list[dict] | None = None,
                    embed_fn: Callable | None = None) -> Iterator[dict]:
    query = question
    if history:
        query = question + " " + history[-1].get("q", "")
    hits = retriever.search(query)
    if not hits:
        yield {"type": "final", "status": "not_found", "answer": NOT_FOUND_MESSAGE, "citations": [],
               "retrieved": [], "reason": "no_relevant_clauses"}
        return
    retrieved = [{"label": h["label"], "score": h["score"], "bm25_rank": h["bm25_rank"],
                  "vector_rank": h["vector_rank"]} for h in hits]
    yield {"type": "retrieved", "clauses": retrieved}
    prompt = build_qa_prompt(question, [h["clause"] for h in hits], history)
    chunks = []
    try:
        for token in llm.chat_stream(QA_SYSTEM, prompt):
            chunks.append(token)
            yield {"type": "token", "text": token}
    except LLMError as exc:
        yield {"type": "error", "message": str(exc)}
        return
    result = verify_answer("".join(chunks), retriever.by_label, embed_fn=embed_fn)
    yield {"type": "final", **result, "retrieved": retrieved}


def explain_clause(clause, llm) -> dict:
    prompt = (
        f"Clause {clause.label}" + (f" ({clause.heading or clause.title})" if (clause.heading or clause.title) else "")
        + ":\n\"\"\"\n" + clause.body[: config.MAX_CLAUSE_CHARS_IN_PROMPT] + "\n\"\"\"\n\n"
        "Explain this clause: plain_explanation (2-4 short sentences), key_points (2-4 bullet points), "
        "watch_out (one sentence on what the reader should be careful about, or 'Nothing unusual' if none)."
    )
    result = llm.chat_json(EXPLAIN_SYSTEM, prompt, EXPLAIN_SCHEMA)
    return {
        "clause": clause.label,
        "plain_explanation": str(result.get("plain_explanation", "")).strip(),
        "key_points": [str(p).strip() for p in result.get("key_points", []) if str(p).strip()][:6],
        "watch_out": str(result.get("watch_out", "")).strip(),
    }
