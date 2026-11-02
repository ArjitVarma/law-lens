import json
import sys
import time

from . import config
from .extractor import process_document
from .facts import extract_facts
from .llm import LLMError, OllamaLLM
from .qa import answer_question, explain_clause
from .retrieval import HybridRetriever
from .risk import RISK_SYSTEM, _risk_prompt, analyse_risks, risk_schema, scan_clause
from .summary import build_summary

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ->  {detail}" if detail else ""))
    return ok


def no_think(text) -> bool:
    return "<think>" not in json.dumps(text, ensure_ascii=False)


def section(title: str) -> None:
    print("\n" + "=" * 70 + f"\n{title}\n" + "=" * 70)


def main() -> int:
    section("1. Health check")
    llm = OllamaLLM()
    h = llm.health()
    print(f"  Model: {h['llm_model']} | Embeddings: {h['embed_model']} | Context: {config.NUM_CTX}")
    if not check("Ollama running and models available", not h["error"], h["error"] or "ok"):
        return 1
    print("  Loading model into memory (first time can take 30-60 s)...")
    t = time.time()
    llm.warmup()
    print(f"  Warm-up took {time.time() - t:.1f} s")

    section("2. Read sample agreement")
    path = config.BASE_DIR / "samples" / "rental_agreement_bhopal.txt"
    text, clauses = process_document(path.name, path.read_bytes())
    facts = extract_facts(clauses)
    check("Clauses found", len(clauses) > 20, f"{len(clauses)} clauses")
    check("PAN/Aadhaar masked", "ABCPS1234K" not in text and "4821 5567" not in text)

    section("3. Summary (LLM JSON schema)")
    t = time.time()
    summary = build_summary(clauses, facts, llm)
    print(f"  Took {time.time() - t:.1f} s")
    print(f"  Type: {summary['agreement_type']}")
    print(f"  Parties: {summary['parties']}")
    print(f"  Purpose: {summary['purpose']}")
    check("LLM summary call worked", "llm_error" not in summary, summary.get("llm_error", ""))
    check("Agreement type is rental", summary["agreement_type"].startswith("Rental"))
    check("Parties found", len(summary["parties"]) >= 2)
    check("No <think> text in summary", no_think(summary))

    section("4. Risk flags (rules -> LLM confirmation)")
    t = time.time()
    risks = analyse_risks(clauses, llm)
    print(f"  Took {time.time() - t:.1f} s for {risks['candidates_checked']} candidate clauses")
    for f in risks["flags"]:
        print(f"  - [{f['severity'].upper():6}] Clause {f['clause']:5} {f['title']}: {f['explanation'][:90]}")
    check("No LLM errors", risks["llm_errors"] == 0, f"{risks['llm_errors']} errors")
    check("Flags were AI-confirmed", any(f["confirmed"] for f in risks["flags"]))
    check("Non-refundable deposit (3.2) flagged",
          any(f["clause"] == "3.2" and f["rule_id"] == "non_refundable_deposit" for f in risks["flags"]))
    check("Termination without notice (5.2) flagged", any(f["clause"] == "5.2" for f in risks["flags"]))
    check("No <think> text in risks", no_think(risks))

    section("5. Same input gives same output (temperature 0 + seed)")
    c32 = next(c for c in clauses if c.label == "3.2")
    hits = scan_clause(c32.body)
    ids = [h["rule_id"] for h in hits]
    a = llm.chat_json(RISK_SYSTEM, _risk_prompt(c32, hits), risk_schema(ids))
    b = llm.chat_json(RISK_SYSTEM, _risk_prompt(c32, hits), risk_schema(ids))
    check("Two identical calls return identical JSON", a == b)

    section("6. Hybrid retrieval with real embeddings")
    import chromadb
    from chromadb.config import Settings

    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    t = time.time()
    retriever = HybridRetriever("smoketest" + "0" * 55, clauses, embed_fn=llm.embed, chroma_client=client)
    print(f"  Embedded {len(retriever.clauses)} clauses in {time.time() - t:.1f} s")
    check("Embedding index built", retriever.collection is not None, retriever.embedding_error or "ok")

    section("7. Q&A with streaming + citation verification")
    questions = [
        ("How much is the security deposit?", "3.1", True),
        ("What is the monthly rent and by which date must it be paid?", "2.1", True),
        ("Can the owner enter the flat without telling me?", "6.1", True),
        ("Are pets allowed in the flat?", None, False),
    ]
    for q, expected, should_answer in questions:
        print(f"\n  Q: {q}")
        t = time.time()
        first = None
        final = None
        streamed = ""
        try:
            for ev in answer_question(q, retriever, llm, embed_fn=llm.embed):
                if ev["type"] == "token":
                    if first is None:
                        first = time.time() - t
                    streamed += ev["text"]
                elif ev["type"] == "final":
                    final = ev
                elif ev["type"] == "error":
                    print("  ERROR:", ev["message"])
        except LLMError as exc:
            print("  ERROR:", exc)
        total = time.time() - t
        print(f"  Raw model answer : {streamed.strip()}")
        if final is None:
            check(f"Answered: {q[:40]}", False, "no final event")
            continue
        print(f"  Shown to user    : {final['answer']}")
        print(f"  Status           : {final['status']} | first token {first or 0:.1f} s | total {total:.1f} s")
        check(f"Stream had no <think> ({q[:30]}...)", "<think>" not in streamed)
        if should_answer:
            retrieved = [r["label"] for r in final.get("retrieved", [])]
            check(f"Search found clause {expected} in top 5", expected in retrieved, f"retrieved={retrieved}")
            cited = [c["label"] for c in final.get("citations", []) if c["supported"]]
            check(f"Verified answer citing {expected}", final["status"] in ("verified", "partial") and expected in cited,
                  f"status={final['status']} cited={cited}")
        else:
            check("Says it couldn't find it (no guessing)", final["status"] == "not_found", final["status"])

    section("8. Explain a clause")
    t = time.time()
    try:
        ex = explain_clause(c32, llm)
        print(f"  Took {time.time() - t:.1f} s")
        print(f"  {ex['plain_explanation']}")
        for p in ex["key_points"]:
            print(f"   * {p}")
        print(f"  Watch out: {ex['watch_out']}")
        check("Explanation returned", bool(ex["plain_explanation"]))
        check("No <think> text in explanation", no_think(ex))
    except LLMError as exc:
        check("Explanation returned", False, str(exc))

    section("RESULT")
    passed = sum(ok for _, ok in RESULTS)
    print(f"  {passed}/{len(RESULTS)} checks passed")
    for name, ok in RESULTS:
        if not ok:
            print(f"  FAILED: {name}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
