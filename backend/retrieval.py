import re
from typing import Callable

from rank_bm25 import BM25Okapi

from . import config

STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be been being this that these those
it its into than then there their them they he she his her you your yours we our us i me my do does did can
could should would will shall may might must not no nor so such any all each other some what which who whom
whose when where why how about above below over under again further once here also very just only own same
too up down out off per via
""".split())

SYNONYMS = {
    "deposit": ["advance", "security"], "rent": ["rental", "licence", "license"],
    "salary": ["ctc", "compensation", "pay", "remuneration"], "quit": ["terminate", "resign", "leave", "notice"],
    "leave": ["terminate", "resign", "vacate"], "fire": ["terminate", "termination"],
    "fine": ["penalty", "fee", "damages"], "late": ["delay", "penalty"], "end": ["terminate", "expiry", "expire"],
    "renew": ["renewal", "renewed", "extend"], "money": ["amount", "rupees", "fee"],
    "refund": ["refundable", "return", "refunded"], "change": ["modify", "amend", "alter"],
    "landlord": ["owner", "licensor"], "tenant": ["licensee"], "boss": ["company", "employer"],
    "job": ["employment", "employee"], "compete": ["competitor", "non-compete"],
}


def stem(word: str) -> str:
    for suffix in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ed", "es", "s", "ly"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokenize(text: str, expand: bool = False) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*", text.lower())
    out = []
    for w in words:
        if w in STOPWORDS or len(w) < 2:
            continue
        out.append(stem(w))
        if expand:
            out += [stem(s) for s in SYNONYMS.get(w, [])]
    return out


def rrf_merge(rankings: list[list[str]], k: int = config.RRF_K, weights: list[float] | None = None) -> list[tuple[str, float]]:
    weights = weights or [1.0] * len(rankings)
    scores: dict[str, float] = {}
    for ranking, w in zip(rankings, weights):
        for rank, item in enumerate(ranking):
            scores[item] = scores.get(item, 0.0) + w / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


CLAUSE_REF_RE = re.compile(r"\b(?:clause|section|para(?:graph)?|article)\s+(\d{1,3}(?:\.\d{1,3})*)", re.I)


class HybridRetriever:
    def __init__(self, doc_id: str, clauses, embed_fn: Callable | None = None, chroma_client=None):
        self.doc_id = doc_id
        all_clauses = [c for c in clauses if c.body]
        self.by_label = {c.label: c for c in all_clauses}
        self.clauses = [c for c in all_clauses if c.body != c.title] or all_clauses
        self.labels = [c.label for c in self.clauses]
        corpus = [tokenize(c.search_text()) or ["empty"] for c in self.clauses]
        self.bm25 = BM25Okapi(corpus)
        self.embed_fn = embed_fn
        self.collection = None
        self.embedding_error = None
        if embed_fn is not None:
            try:
                self._build_vectors(chroma_client)
            except Exception as exc:
                self.embedding_error = str(exc)
                self.collection = None

    def _build_vectors(self, chroma_client) -> None:
        if chroma_client is None:
            chroma_client = get_chroma_client()
        name = collection_name(self.doc_id)
        collection = chroma_client.get_or_create_collection(
            name=name, embedding_function=None, metadata={"hnsw:space": "cosine"}
        )
        if collection.count() != len(self.clauses):
            if collection.count():
                chroma_client.delete_collection(name)
                collection = chroma_client.get_or_create_collection(
                    name=name, embedding_function=None, metadata={"hnsw:space": "cosine"}
                )
            texts = [c.search_text() for c in self.clauses]
            vectors = self.embed_fn(texts, "document")
            collection.add(ids=self.labels, embeddings=vectors, documents=texts,
                           metadatas=[{"label": c.label} for c in self.clauses])
        self.collection = collection

    def bm25_rank(self, query: str, n: int = config.BM25_CANDIDATES) -> list[str]:
        tokens = tokenize(query, expand=True)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [self.labels[i] for i in order[:n] if scores[i] > 0]

    def vector_rank(self, query: str, n: int = config.EMBED_CANDIDATES) -> list[str]:
        if self.collection is None:
            return []
        try:
            qvec = self.embed_fn([query], "query")[0]
            res = self.collection.query(query_embeddings=[qvec], n_results=min(n, len(self.labels)))
            return list(res["ids"][0])
        except Exception as exc:
            self.embedding_error = str(exc)
            return []

    def search(self, query: str, top_k: int = config.RETRIEVAL_TOP_K) -> list[dict]:
        bm = self.bm25_rank(query)
        vec = self.vector_rank(query)
        merged = rrf_merge([bm, vec]) if vec else rrf_merge([bm])
        explicit = []
        for m in CLAUSE_REF_RE.finditer(query):
            ref = m.group(1)
            if ref in self.by_label and self.by_label[ref] in self.clauses:
                explicit.append(ref)
            else:
                explicit += [l for l in self.labels if l.startswith(ref + ".")]
        ordered = explicit + [label for label, _ in merged if label not in explicit]
        score_map = dict(merged)
        results = []
        for label in ordered[:top_k]:
            results.append({
                "label": label,
                "score": round(score_map.get(label, 1.0), 5),
                "bm25_rank": bm.index(label) + 1 if label in bm else None,
                "vector_rank": vec.index(label) + 1 if label in vec else None,
                "clause": self.by_label[label],
            })
        return results


def collection_name(doc_id: str) -> str:
    return f"doc_{doc_id[:40]}"


def delete_vectors(doc_id: str, chroma_client=None) -> None:
    client = chroma_client or get_chroma_client()
    try:
        client.delete_collection(collection_name(doc_id))
    except Exception:
        pass


def delete_all_vectors(chroma_client=None) -> None:
    client = chroma_client or get_chroma_client()
    for col in client.list_collections():
        name = col if isinstance(col, str) else col.name
        if name.startswith("doc_"):
            try:
                client.delete_collection(name)
            except Exception:
                pass


_chroma_client = None


def get_chroma_client():
    global _chroma_client
    if _chroma_client is None:
        import chromadb
        from chromadb.config import Settings

        config.ensure_dirs()
        _chroma_client = chromadb.PersistentClient(
            path=str(config.CHROMA_DIR), settings=Settings(anonymized_telemetry=False, allow_reset=False)
        )
    return _chroma_client
