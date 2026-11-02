import chromadb
from chromadb.config import Settings

from backend.calendar_export import build_ics, key_dates
from backend.facts import extract_facts
from backend.qa import answer_question, build_qa_prompt
from backend.retrieval import HybridRetriever, rrf_merge, tokenize
from backend.risk import analyse_risks, find_candidates, scan_clause
from tests.conftest import FakeLLM, fake_embed


def test_tokenize_and_synonyms():
    assert "deposit" in tokenize("The DEPOSIT is ...")
    assert "advance" in tokenize("deposit", expand=True)
    assert "the" not in tokenize("the rent")


def test_rrf_merge_rewards_agreement():
    merged = rrf_merge([["a", "b", "c"], ["b", "a", "d"]])
    assert merged[0][0] in ("a", "b") and {merged[0][0], merged[1][0]} == {"a", "b"}
    assert [x for x, _ in merged][-1] in ("c", "d")


def test_bm25_finds_right_clauses(rental_clauses):
    r = HybridRetriever("t" * 64, rental_clauses)
    assert r.search("Can the landlord enter my flat without telling me?")[0]["label"] == "6.1"
    top = [h["label"] for h in r.search("Will I get my security deposit back?")]
    assert "3.2" in top[:3] and "3.1" in top[:3]
    assert r.search("explain clause 9.1")[0]["label"] == "9.1"
    assert [h["label"] for h in r.search("tell me about clause 3")][:3] == ["3.1", "3.2", "3.3"]


def test_hybrid_with_chroma(rental_clauses):
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    r = HybridRetriever("h" * 64, rental_clauses, embed_fn=fake_embed, chroma_client=client)
    assert r.collection is not None and r.collection.count() == len(r.clauses)
    hits = r.search("security deposit refund")
    assert hits[0]["vector_rank"] is not None or hits[0]["bm25_rank"] is not None
    assert any(h["label"].startswith("3.") for h in hits[:3])
    again = HybridRetriever("h" * 64, rental_clauses, embed_fn=fake_embed, chroma_client=client)
    assert again.collection.count() == len(r.clauses)


def test_prompt_contains_only_retrieved_clauses(rental_clauses):
    r = HybridRetriever("p" * 64, rental_clauses)
    hits = r.search("security deposit")
    prompt = build_qa_prompt("What is the deposit?", [h["clause"] for h in hits])
    assert "[Clause 3.1]" in prompt
    assert "courts at Bhopal" not in prompt


def test_answer_question_stream_and_verify(rental_clauses):
    r = HybridRetriever("q" * 64, rental_clauses)
    events = list(answer_question("How much is the security deposit?", r, FakeLLM()))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "retrieved" and "token" in kinds and kinds[-1] == "final"
    assert events[-1]["status"] == "verified"
    bad = list(answer_question("Deposit?", r, FakeLLM(answer="It is ₹99,999 [Clause 3.1].")))
    assert bad[-1]["status"] == "not_found"


def test_rule_engine_flags(rental_clauses):
    assert {h["rule_id"] for h in scan_clause("This deposit is non-refundable and renews automatically.")} == {
        "non_refundable_deposit", "automatic_renewal"}
    assert scan_clause("The tenant shall keep the premises clean.") == []
    labels = {c["clause"].label for c in find_candidates(rental_clauses)}
    assert {"1.2", "2.2", "3.2", "5.2", "6.1", "8.1", "9.1"} <= labels
    assert "7.1" not in labels and "10.1" not in labels


def test_two_stage_risk_with_llm(rental_clauses):
    llm = FakeLLM()
    result = analyse_risks(rental_clauses, llm)
    assert result["llm_used"] and result["candidates_checked"] >= 7
    assert all(f["confirmed"] for f in result["flags"])
    assert not any(f["rule_id"] == "one_sided_costs" for f in result["flags"])
    assert result["rejected_by_llm"] >= 1
    prompts = [u for kind, u in llm.calls if kind == "json"]
    assert all("Clause 10.1" not in p for p in prompts)


def test_risk_without_llm_falls_back_to_rules(rental_clauses):
    result = analyse_risks(rental_clauses, None)
    assert result["flags"] and all(f["source"] == "rules" for f in result["flags"])
    assert result["flags"][0]["severity"] == "high"


def test_key_dates_and_ics(rental_clauses):
    events = key_dates(extract_facts(rental_clauses))
    kinds = {e["kind"]: e for e in events}
    assert kinds["start"]["date"] == "2026-04-01"
    assert kinds["end"]["date"] == "2027-02-28"
    assert kinds["lock_in_end"]["date"] == "2026-09-30"
    assert kinds["payment"]["rrule"] == "FREQ=MONTHLY;BYMONTHDAY=5;UNTIL=20270228"
    assert any(e["kind"] == "notice_deadline" and e["date"] == "2027-01-30" for e in events)
    ics = build_ics(events, "Rental", "abc")
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == len(events)
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
