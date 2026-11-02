import pytest

from backend.extractor import process_document
from backend.facts import (extract_dates, extract_durations, extract_facts, extract_money, format_inr,
                           mask_pii, parse_date, words_to_number)


@pytest.mark.parametrize("text,amount", [
    ("monthly rent of ₹15,000", 15000),
    ("rent of Rs. 15000/- per month", 15000),
    ("a CTC of INR 1.5 lakh per annum", 150000),
    ("deposit of Rs 2,00,000 only", 200000),
    ("fee of 50,000/- payable", 50000),
    ("loan of ₹2 crore", 20000000),
    ("fine of rupees 750", 750),
    ("pay Rupees Forty Five Thousand only", 45000),
    ("INR 12.5k bonus", 12500),
])
def test_money_formats(text, amount):
    found = extract_money(text)
    assert found, text
    assert found[0]["amount"] == amount


def test_money_category_and_period():
    m = extract_money("The Tenant shall pay a monthly rent of ₹15,000/- (Rupees Fifteen Thousand only) per month.")
    assert len(m) == 1
    assert m[0]["category"] == "rent" and m[0]["period"] == "month"
    p = extract_money("the Tenant shall pay a late fee of Rs. 500/- per day of delay")
    assert p[0]["category"] == "penalty" and p[0]["period"] == "day"


def test_plain_numbers_are_not_money():
    assert extract_money("Flat No. 302 on 14 Shyamla Hills, Bhopal 462002") == []


def test_words_to_number():
    assert words_to_number("Two Lakh Fifty Thousand") == 250000
    assert words_to_number("one crore") == 10000000
    assert words_to_number("nine hundred and ninety nine") == 999
    assert words_to_number("banana") is None


def test_format_inr_indian_grouping():
    assert format_inr(150000) == "₹1,50,000"
    assert format_inr(12345678) == "₹1,23,45,678"
    assert format_inr(999) == "₹999"


@pytest.mark.parametrize("s,iso", [
    ("1st April 2026", "2026-04-01"), ("25th day of March 2026", "2026-03-25"),
    ("April 1, 2026", "2026-04-01"), ("05/01/2027", "2027-01-05"), ("2026-12-31", "2026-12-31"),
    ("31 Dec 2026", "2026-12-31"),
])
def test_parse_dates_day_first(s, iso):
    assert parse_date(s).isoformat() == iso


def test_date_categories():
    d = extract_dates("This agreement is effective from 1st December 2026 and remains in force until 31st May 2027.")
    assert [(x["category"], x["date"]) for x in d] == [("start", "2026-12-01"), ("end", "2027-05-31")]


def test_durations_and_notice():
    d = extract_durations("either party may terminate by giving ninety (90) days' written notice")
    assert d[0]["value"] == 90 and d[0]["unit"] == "day" and d[0]["category"] == "notice_period"
    d = extract_durations("lock-in period of six (6) months")
    assert d[0]["category"] == "lock_in" and d[0]["value"] == 6
    assert extract_durations("aged about 54 years, residing at") == []


def test_full_facts_rental(rental_clauses):
    f = extract_facts(rental_clauses)
    assert f["agreement_type_guess"] == "Rental / Lease Agreement"
    assert f["start_date"] == "2026-04-01"
    assert f["end_date"] == "2027-02-28" and f["end_date_derived"]
    assert f["duration"] == "11 months"
    assert f["lock_in"]["display"] == "6 months"
    cats = {m["category"]: m["amount"] for m in f["money"]}
    assert cats["rent"] == 15000 and cats["security_deposit"] == 45000 and cats["penalty"] == 500
    assert [p["day"] for p in f["payment_days"]] == [5]
    assert {"name": "Mr. Rajesh Kumar Sharma", "role": "Owner"} in f["parties_guess"]
    assert {"name": "Ms. Priya Verma", "role": "Tenant"} in f["parties_guess"]


def test_full_facts_job_offer(offer_bytes):
    _, clauses = process_document("o.txt", offer_bytes)
    f = extract_facts(clauses)
    assert f["agreement_type_guess"].startswith("Job Offer")
    assert f["start_date"] == "2027-01-05"
    assert f["end_date"] is None
    amounts = {m["amount"] for m in f["money"]}
    assert {650000, 48000, 50000, 200000} <= amounts
    assert [n["display"] for n in f["notice_periods"]] == ["90 days"]
    assert any(d["category"] == "deadline" and d["date"] == "2026-11-20" for d in f["dates"])


def test_mask_pii():
    text, counts = mask_pii("PAN ABCPS1234K and Aadhaar 4821 5567 9032 / 482155679032, phone 9876543210")
    assert "ABCPS1234K" not in text and "4821 5567" not in text and "48215567" not in text
    assert counts == {"pan": 1, "aadhaar": 2}
    assert "9876543210" in text
    assert "XXXX XXXX 9032" in text


def test_mask_does_not_touch_amounts():
    text, counts = mask_pii("Rs. 1,50,000 and 2,00,00,000")
    assert text == "Rs. 1,50,000 and 2,00,00,000" and counts["aadhaar"] == 0
