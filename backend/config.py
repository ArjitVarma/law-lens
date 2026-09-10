import os
from pathlib import Path

import psutil

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CLAUSEGUARD_DATA_DIR", BASE_DIR / "data"))
CHROMA_DIR = DATA_DIR / "chroma"
DB_PATH = DATA_DIR / "clauseguard.sqlite3"

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
BACKEND_HOST = os.getenv("CLAUSEGUARD_BIND", "127.0.0.1")
BACKEND_PORT = int(os.getenv("CLAUSEGUARD_PORT", "8000"))
BACKEND_URL = os.getenv("CLAUSEGUARD_BACKEND_URL", f"http://127.0.0.1:{BACKEND_PORT}")

SMALL_MODEL = "qwen3.5:4b"
LARGE_MODEL = "qwen3.5:9b"
EMBED_MODEL = os.getenv("CLAUSEGUARD_EMBED_MODEL", "nomic-embed-text")


def total_ram_gb() -> float:
    return psutil.virtual_memory().total / (1024 ** 3)


def pick_model(ram_gb: float | None = None) -> str:
    ram = total_ram_gb() if ram_gb is None else ram_gb
    return LARGE_MODEL if ram >= 12 else SMALL_MODEL


LLM_MODEL = os.getenv("CLAUSEGUARD_MODEL") or pick_model()

TEMPERATURE = 0
SEED = 42
NUM_CTX = int(os.getenv("CLAUSEGUARD_NUM_CTX", "4096"))
KEEP_ALIVE = os.getenv("CLAUSEGUARD_KEEP_ALIVE", "30m")
LLM_TIMEOUT = float(os.getenv("CLAUSEGUARD_LLM_TIMEOUT", "300"))

MAX_UPLOAD_MB = 20
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}

RETRIEVAL_TOP_K = 5
BM25_CANDIDATES = 15
EMBED_CANDIDATES = 15
RRF_K = 60
MAX_RISK_CANDIDATES = 25
MAX_CLAUSE_CHARS_IN_PROMPT = 1800

ANALYSIS_VERSION = "1"

DISCLAIMER = (
    "Law Lens is an assistive tool that helps you read agreements. "
    "It is not legal advice and can make mistakes. Always read the full "
    "agreement and consult a qualified lawyer before signing or acting on it."
)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
