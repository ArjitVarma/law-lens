import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import config

_lock = threading.Lock()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Cache:
    def __init__(self, db_path: Path | str = config.DB_PATH):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    text TEXT NOT NULL,
                    clauses_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS results (
                    doc_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    model TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (doc_id, kind, model)
                )"""
            )

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save_document(self, doc_id: str, filename: str, text: str, clauses: list[dict]) -> None:
        with _lock, self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO documents VALUES (?, ?, ?, ?, ?)",
                (doc_id, filename, text, json.dumps(clauses, ensure_ascii=False), time.time()),
            )

    def get_document(self, doc_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        if not row:
            return None
        return {"doc_id": row["doc_id"], "filename": row["filename"], "text": row["text"],
                "clauses": json.loads(row["clauses_json"]), "created_at": row["created_at"]}

    def list_documents(self, limit: int = 20) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT doc_id, filename, created_at FROM documents ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_result(self, doc_id: str, kind: str, model: str):
        with self._conn() as conn:
            row = conn.execute(
                "SELECT payload FROM results WHERE doc_id = ? AND kind = ? AND model = ?", (doc_id, kind, model)
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def set_result(self, doc_id: str, kind: str, model: str, payload) -> None:
        with _lock, self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO results VALUES (?, ?, ?, ?, ?)",
                (doc_id, kind, model, json.dumps(payload, ensure_ascii=False), time.time()),
            )

    def delete_document(self, doc_id: str) -> bool:
        with _lock, self._conn() as conn:
            conn.execute("DELETE FROM results WHERE doc_id = ?", (doc_id,))
            cur = conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            return cur.rowcount > 0

    def clear_all(self) -> int:
        with _lock, self._conn() as conn:
            count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            conn.execute("DELETE FROM results")
            conn.execute("DELETE FROM documents")
            return count

    def delete_results(self, doc_id: str) -> None:
        with _lock, self._conn() as conn:
            conn.execute("DELETE FROM results WHERE doc_id = ?", (doc_id,))
