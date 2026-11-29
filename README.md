<p align="left"><img src="frontend/assets/lawlens_logo.png" alt="Law Lens" height="72"></p>

# Law Lens: Private, Offline AI Agreement Analyzer

Law Lens reads agreements such as rental agreements, job offers, service contracts and loan agreements, and explains them in simple English. **Everything runs on your own laptop.** The document never leaves your machine, and after a one-time setup the app works with the internet turned off.

> ⚖️ **Disclaimer:** Law Lens is an assistive tool, not legal advice. It can make mistakes. Always read the full agreement and talk to a qualified lawyer before signing.

## Features

- **Summary card:** agreement type, parties, dates, duration, ₹ amounts and notice periods, each linked to its clause.
- **Risk flags:** risky or one-sided clauses with a severity (serious, check this, minor) and a plain-English explanation.
- **Ask questions:** answers cite the exact clause, and the supporting words are highlighted.
- **Verified answers:** every citation is checked in code. If the agreement doesn't support an answer, the app says *"I couldn't find this in the agreement."*
- **Explain any clause** in simple words.
- **Key dates** timeline with `.ics` export for Google Calendar or Outlook.
- **Privacy:** PAN and Aadhaar numbers are masked, telemetry is off, and every server listens only on `127.0.0.1`.
- Recent agreements list with delete and clear all, and a light/dark theme switch.

## Tech stack

| Part | Technology |
|---|---|
| Local AI | [Ollama](https://ollama.com) with `qwen3.5:9b` (or `qwen3.5:4b` on less than 12 GB RAM) and `nomic-embed-text` |
| Backend | FastAPI, Uvicorn |
| Frontend | Streamlit |
| Search | BM25 (`rank-bm25`) + ChromaDB vectors, merged with Reciprocal Rank Fusion |
| Documents | PyMuPDF, python-docx, dateparser, regex |
| Storage | SQLite cache |
| Tests | pytest with a mock LLM |

## Quick start (Windows)

1. **Install Python 3.11 to 3.13** from <https://www.python.org/downloads/> and tick **"Add python.exe to PATH"**.
2. **Install Ollama:** `winget install --id Ollama.Ollama -e` or download it from <https://ollama.com/download>.
3. **Download the models** (one time, needs internet):
   ```bat
   ollama pull qwen3.5:9b
   ollama pull nomic-embed-text
   ```
   On 8 GB RAM, pull `qwen3.5:4b` instead of `qwen3.5:9b`.
4. **Double-click `run_backend.bat`.** The first run creates the Python environment and installs everything, which takes a few minutes. Keep the window open.
5. **Double-click `run_frontend.bat`**, then open <http://127.0.0.1:8501>.
6. Upload a file from the `samples` folder to try it.

### Manual setup (Windows, macOS, Linux)

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m backend.healthcheck
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
In a second terminal:
```bash
.venv\Scripts\activate
streamlit run frontend/app.py --server.address 127.0.0.1
```
On macOS/Linux you can also use `./run_backend.sh` and `./run_frontend.sh`.

To test the real model end to end, run `python -m backend.smoketest`.

### Settings (optional environment variables)

The settings use the `CLAUSEGUARD_` prefix from the project's earlier working name.

| Variable | Default | Meaning |
|---|---|---|
| `CLAUSEGUARD_MODEL` | picked by RAM | Force a model, e.g. `qwen3.5:4b` |
| `CLAUSEGUARD_EMBED_MODEL` | `nomic-embed-text` | Embedding model |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Where Ollama runs |
| `CLAUSEGUARD_DATA_DIR` | `./data` | SQLite cache and ChromaDB folder |
| `CLAUSEGUARD_NUM_CTX` | `4096` | Context window |
| `CLAUSEGUARD_KEEP_ALIVE` | `30m` | How long Ollama keeps the model loaded |

## Docker

Needs Docker Desktop with at least 10 GB of RAM.

```bash
copy .env.example .env      # macOS/Linux: cp .env.example .env
docker compose up --build
```
Then open <http://127.0.0.1:8501>. The first run downloads the models into a volume, and after that the stack runs offline. All ports are bound to `127.0.0.1`.

## Running the tests

```bash
python -m pytest
```
71 tests run without Ollama, using a mock LLM. They cover extraction, facts, PII masking, risk rules, retrieval, citation verification, calendar export and every API route.

## How it works

The language model is used only where language understanding is needed. Everything else is plain code that can be checked.

1. **Facts come from code.** Amounts, dates and durations are extracted with regex and `dateparser`, including Indian formats like `₹15,000`, `Rs. 15000/-`, `INR 1.5 lakh` and `Rupees Forty Five Thousand only`.
2. **Two-stage risk detection.** A rule engine with 12 risk types finds candidate clauses, then the LLM confirms each one, sets the severity and explains it.
3. **Hybrid search.** BM25 and vector search each rank the clauses, the lists are merged with Reciprocal Rank Fusion (`score = Σ 1/(60 + rank)`), and only the top 5 clauses go into the prompt.
4. **Citation check.** Each answer sentence must cite a clause that exists, share enough words with it, and contain only numbers that appear in it. Unsupported sentences are removed.
5. **Repeatable and fast.** JSON-schema outputs, `temperature=0`, `seed=42`, results cached by the file's SHA-256 hash, and streamed answers.

```
Streamlit UI ──HTTP (127.0.0.1)──▶ FastAPI backend ──▶ Ollama (127.0.0.1)
                                     │
                                     ├─ extractor → facts → summary
                                     ├─ risk: rules → LLM confirmation
                                     ├─ retrieval: BM25 + ChromaDB → RRF
                                     ├─ qa: prompt → stream → verify
                                     └─ cache: SQLite (SHA-256 key)
```

### Project structure

| File | What it does |
|---|---|
| `backend/config.py` | Settings; picks the model by available RAM |
| `backend/extractor.py` | Reads PDF/DOCX/TXT, cleans text and splits it into clauses |
| `backend/facts.py` | Money, dates, durations, parties; PAN/Aadhaar masking |
| `backend/summary.py` | Builds the summary card |
| `backend/risk.py` | 12-rule engine and LLM confirmation |
| `backend/retrieval.py` | BM25, ChromaDB and RRF |
| `backend/qa.py` | Answers, streaming, citation verification, clause explanation |
| `backend/llm.py` | Ollama client |
| `backend/cache.py` | SQLite storage |
| `backend/calendar_export.py` | Key dates and `.ics` export |
| `backend/main.py` | FastAPI routes |
| `frontend/app.py` | Streamlit UI |

### API

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Ollama status, models, RAM |
| POST | `/upload` | Upload a file, returns `doc_id` |
| GET | `/analysis/{doc_id}` | Summary, risks, clauses and key dates |
| POST | `/ask` | Streamed, verified answer |
| POST | `/explain` | Simple explanation of a clause |
| GET | `/export-dates/{doc_id}` | Download `.ics` |
| DELETE | `/documents/{doc_id}` | Delete one agreement |
| DELETE | `/documents` | Delete all agreements |

Interactive docs: <http://127.0.0.1:8000/docs>

## Sample agreements

| File | What it shows |
|---|---|
| `samples/rental_agreement_bhopal` | Non-refundable deposit, auto-renewal at +10%, uncapped late fee, entry without notice |
| `samples/job_offer_letter` | ₹2 lakh training bond, 2-year non-compete, termination with immediate effect |
| `samples/freelance_service_agreement.txt` | Weekly delay penalty, "sole discretion" payment, pre-existing IP transfer |

Try asking: *"How much is the deposit and will I get it back?"* or *"Are pets allowed?"* (the correct answer is that it isn't in the agreement).

## Troubleshooting

| Problem | Fix |
|---|---|
| `Cannot reach Ollama` | Open the Ollama app or run `ollama serve` |
| `Missing model(s)` | Run the `ollama pull` command it shows |
| `.bat` window shows an environment error | Delete the `.venv` folder and run `run_backend.bat` again |
| "This PDF has no selectable text" | It's a scanned PDF. Use a text PDF or DOCX. |
| Out of memory or slow | Use `qwen3.5:4b` and close other apps |

## Limitations

- Scanned (image) PDFs are not supported yet.
- Tuned for Indian English agreements; unusual wording can be missed.
- Small models can misjudge severity, so the clause text is always shown.
- This is not legal advice.
