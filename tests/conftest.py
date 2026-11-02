import hashlib
import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLES = ROOT / "samples"


def fake_embed(texts, kind="document"):
    vectors = []
    for t in texts:
        v = [0.0] * 64
        for w in re.findall(r"[a-z]+", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        vectors.append([x / n for x in v])
    return vectors


class FakeLLM:
    model = "fake-model"
    embed_model = "fake-embed"
    host = "fake://ollama"

    def __init__(self, answer=None):
        self.answer = answer
        self.calls = []

    def health(self):
        return {"ollama_running": True, "llm_model": self.model, "embed_model": self.embed_model,
                "llm_available": True, "embed_available": True, "host": self.host, "error": None}

    def warmup(self):
        pass

    def chat_json(self, system, user, schema):
        self.calls.append(("json", user))
        props = schema["properties"]
        if "assessments" in props:
            ids = props["assessments"]["items"]["properties"]["rule_id"]["enum"]
            return {"assessments": [{"rule_id": i, "is_risky": i != "one_sided_costs", "severity": "high",
                                     "explanation": f"Fake explanation for {i}.", "favours": "Owner"} for i in ids]}
        if "agreement_type" in props:
            return {"agreement_type": "Rental / Lease Agreement",
                    "parties": [{"name": "Rajesh Kumar Sharma", "role": "Owner"},
                                {"name": "Invented Person Who Is Not There", "role": "Broker"}],
                    "purpose": "Renting a flat in Bhopal."}
        return {"plain_explanation": "This clause says something simple.", "key_points": ["Point one", "Point two"],
                "watch_out": "Nothing unusual"}

    def chat_stream(self, system, user):
        self.calls.append(("stream", user))
        if self.answer is not None:
            text = self.answer
        else:
            m = re.search(r"\[(Clause [^\]]+|P\d+|Preamble)\](?: \([^)]*\))?\n(.+)", user)
            label, body = m.group(1), m.group(2)
            first = re.split(r"(?<=[.])\s", body)[0].rstrip(".")
            text = f"{first} [{label}]."
        for i in range(0, len(text), 7):
            yield text[i : i + 7]

    def embed(self, texts, kind="document"):
        return fake_embed(texts, kind)


@pytest.fixture
def rental_bytes():
    return (SAMPLES / "rental_agreement_bhopal.txt").read_bytes()


@pytest.fixture
def offer_bytes():
    return (SAMPLES / "job_offer_letter.txt").read_bytes()


@pytest.fixture
def service_bytes():
    return (SAMPLES / "freelance_service_agreement.txt").read_bytes()


@pytest.fixture
def rental_clauses(rental_bytes):
    from backend.extractor import process_document

    return process_document("rental.txt", rental_bytes)[1]


@pytest.fixture
def api(tmp_path, monkeypatch):
    from backend import config, llm, main, retrieval

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(retrieval, "_chroma_client", None)
    fake = FakeLLM()
    llm.set_llm(fake)
    main.reset_state()
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        client.fake = fake
        yield client
    llm.set_llm(None)
    main.reset_state()
    retrieval._chroma_client = None
