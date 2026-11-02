import pytest

from backend.qa import NOT_FOUND_MESSAGE, parse_citations, split_sentences, strip_citations, verify_answer
from tests.conftest import fake_embed


@pytest.fixture
def by_label(rental_clauses):
    return {c.label: c for c in rental_clauses}


def test_parse_citation_styles():
    text = ("A [Clause 3.1]. B [Clause 3.2, 3.3]. C [Clauses 2.1 and 2.2]. D [P2]. E [Preamble]. "
            "See Section 5.1. Not a cite [note].")
    assert parse_citations(text) == ["3.1", "3.2", "3.3", "2.1", "2.2", "P2", "Preamble", "5.1"]


def test_strip_citations_and_sentences():
    assert strip_citations("Rent is ₹15,000 [Clause 2.1].") == "Rent is ₹15,000."
    assert split_sentences("Rent is Rs. 15,000. Deposit is 1.5 lakh. Done") == [
        "Rent is Rs. 15,000.", "Deposit is 1.5 lakh.", "Done"]


def test_supported_answer_is_verified(by_label):
    answer = ("The security deposit is Rs. 45000/- [Clause 3.1]. It is non-refundable if the tenant vacates "
              "before the lock-in period of six months [Clause 3.2].")
    r = verify_answer(answer, by_label)
    assert r["status"] == "verified"
    assert [c["label"] for c in r["citations"] if c["supported"]] == ["3.1", "3.2"]


def test_wrong_number_is_rejected(by_label):
    r = verify_answer("The security deposit is Rs. 60,000 [Clause 3.1].", by_label)
    assert r["status"] == "not_found" and r["answer"] == NOT_FOUND_MESSAGE


def test_number_written_in_words_in_clause_is_accepted(by_label):
    r = verify_answer("The deposit is 45000 rupees, which is Forty Five Thousand [Clause 3.1].", by_label)
    assert r["status"] == "verified"


def test_nonexistent_clause_is_rejected(by_label):
    r = verify_answer("The deposit is fully refundable [Clause 14.2].", by_label)
    assert r["status"] == "not_found" and r["reason"] == "cited_clause_missing"
    assert r["invalid_citations"] == ["14.2"]


def test_unrelated_claim_is_rejected(by_label):
    r = verify_answer("Pets are allowed with permission of the society [Clause 3.1].", by_label)
    assert r["status"] == "not_found"


def test_partial_answer_removes_unsupported_sentence(by_label):
    r = verify_answer("The rent is ₹15,000 per month [Clause 2.1]. You can keep a dog in the flat [Clause 2.1].",
                      by_label)
    assert r["status"] == "partial"
    assert "dog" not in r["answer"] and "15,000" in r["answer"]
    assert r["removed"][0]["sentence"].startswith("You can keep a dog")


def test_no_citation_and_not_found(by_label):
    assert verify_answer("The rent is 15000.", by_label)["reason"] == "no_citation"
    assert verify_answer("NOT_FOUND", by_label)["status"] == "not_found"
    assert verify_answer("", by_label)["status"] == "not_found"


def test_uncited_sentence_uses_following_citation(by_label):
    r = verify_answer("The owner can enter the premises at any time. This needs no prior notice [Clause 6.1].",
                      by_label)
    assert r["status"] == "verified"


def test_semantic_rescue_with_embeddings(by_label):
    claim = "Tenant agents Owner Premises inspection repairs prospective tenants enter [Clause 6.1]."
    assert verify_answer(claim, by_label, embed_fn=fake_embed)["status"] == "verified"
