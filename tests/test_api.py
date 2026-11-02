import json


def upload(api, name, data):
    r = api.post("/upload", files={"file": (name, data, "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(api):
    r = api.get("/health").json()
    assert r["ok"] is True and "not legal advice" in r["disclaimer"]


def test_upload_analysis_and_cache(api, rental_bytes):
    first = upload(api, "rental.txt", rental_bytes)
    assert first["cached"] is False and first["clauses"] > 20
    again = upload(api, "renamed.txt", rental_bytes)
    assert again["cached"] is True and again["doc_id"] == first["doc_id"]

    a = api.get(f"/analysis/{first['doc_id']}").json()
    assert a["cached"] is False and a["llm_used"] and a["hybrid_search"]
    s = a["summary"]
    assert s["agreement_type"] == "Rental / Lease Agreement"
    assert [p["name"] for p in s["parties"]] == ["Rajesh Kumar Sharma"]
    assert s["key_money"]["rent"]["amount"] == 15000
    assert a["risks"]["counts"]["high"] > 0
    assert "ABCPS1234K" not in json.dumps(a)

    calls_before = len(api.fake.calls)
    b = api.get(f"/analysis/{first['doc_id']}").json()
    assert b["cached"] is True and len(api.fake.calls) == calls_before


def test_ask_streams_and_verifies(api, rental_bytes):
    doc = upload(api, "rental.txt", rental_bytes)
    with api.stream("POST", "/ask", json={"doc_id": doc["doc_id"], "question": "Can the owner enter my flat?"}) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    assert sum(e["type"] == "token" for e in events) > 1
    final = events[-1]
    assert final["type"] == "final" and final["status"] == "verified"
    retrieved = [c["label"] for c in final["retrieved"]]
    assert "6.1" in retrieved
    assert final["citations"][0]["label"] in retrieved


def test_ask_rejects_hallucination(api, rental_bytes):
    doc = upload(api, "rental.txt", rental_bytes)
    api.fake.answer = "Yes, pets are allowed in the flat [Clause 22.4]."
    with api.stream("POST", "/ask", json={"doc_id": doc["doc_id"], "question": "Are pets allowed?"}) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    final = events[-1]
    assert final["status"] == "not_found"
    assert final["answer"] == "I couldn't find this in the agreement."


def test_explain_and_cache(api, rental_bytes):
    doc = upload(api, "rental.txt", rental_bytes)
    r = api.post("/explain", json={"doc_id": doc["doc_id"], "clause": "3.2"}).json()
    assert r["plain_explanation"] and r["cached"] is False and "non-refundable" in r["clause_text"]
    assert api.post("/explain", json={"doc_id": doc["doc_id"], "clause": "3.2"}).json()["cached"] is True
    assert api.post("/explain", json={"doc_id": doc["doc_id"], "clause": "99"}).status_code == 404


def test_export_dates(api, rental_bytes):
    doc = upload(api, "rental.txt", rental_bytes)
    r = api.get(f"/export-dates/{doc['doc_id']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "BEGIN:VEVENT" in r.text and "RRULE:FREQ=MONTHLY" in r.text


def test_bad_uploads(api):
    assert api.post("/upload", files={"file": ("a.exe", b"x", "application/octet-stream")}).status_code == 400
    assert api.post("/upload", files={"file": ("a.txt", b"", "text/plain")}).status_code == 400
    assert api.get("/analysis/doesnotexist").status_code == 404


def test_works_without_ollama(api, rental_bytes):
    from backend import main

    api.fake.health = lambda: {"ollama_running": False, "llm_model": "m", "embed_model": "e",
                               "llm_available": False, "embed_available": False, "host": "x",
                               "error": "Cannot reach Ollama"}
    main._health["value"] = None
    doc = upload(api, "rental.txt", rental_bytes)
    a = api.get(f"/analysis/{doc['doc_id']}").json()
    assert a["llm_used"] is False and a["risks"]["flags"]
    assert a["summary"]["start_date"] == "2026-04-01"
    assert api.post("/ask", json={"doc_id": doc["doc_id"], "question": "deposit?"}).status_code == 503


def test_delete_one_document(api, rental_bytes, offer_bytes):
    from backend import retrieval

    a = upload(api, "rental.txt", rental_bytes)["doc_id"]
    b = upload(api, "offer.txt", offer_bytes)["doc_id"]
    api.get(f"/analysis/{a}")
    api.post("/explain", json={"doc_id": a, "clause": "3.2"})
    names = [c if isinstance(c, str) else c.name for c in retrieval.get_chroma_client().list_collections()]
    assert retrieval.collection_name(a) in names

    r = api.delete(f"/documents/{a}")
    assert r.status_code == 200 and r.json() == {"deleted": a}
    assert [d["doc_id"] for d in api.get("/documents").json()] == [b]
    assert api.get(f"/analysis/{a}").status_code == 404
    names = [c if isinstance(c, str) else c.name for c in retrieval.get_chroma_client().list_collections()]
    assert retrieval.collection_name(a) not in names
    assert api.delete(f"/documents/{a}").status_code == 404

    again = upload(api, "rental.txt", rental_bytes)
    assert again["cached"] is False and again["analysis_cached"] is False


def test_clear_all_documents(api, rental_bytes, offer_bytes, service_bytes):
    from backend import retrieval

    for name, data in (("r.txt", rental_bytes), ("o.txt", offer_bytes), ("s.txt", service_bytes)):
        doc = upload(api, name, data)
        api.get(f"/analysis/{doc['doc_id']}")
    assert len(api.get("/documents").json()) == 3
    r = api.delete("/documents")
    assert r.status_code == 200 and r.json() == {"deleted": 3}
    assert api.get("/documents").json() == []
    names = [c if isinstance(c, str) else c.name for c in retrieval.get_chroma_client().list_collections()]
    assert not [n for n in names if n.startswith("doc_")]
    assert api.delete("/documents").json() == {"deleted": 0}
