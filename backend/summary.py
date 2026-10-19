from .llm import LLMError

AGREEMENT_TYPES = [
    "Rental / Lease Agreement",
    "Job Offer / Employment Agreement",
    "Non-Disclosure Agreement (NDA)",
    "Service Agreement",
    "Loan Agreement",
    "General Agreement",
]

SUMMARY_SYSTEM = (
    "You read the opening part of an agreement and identify what kind of agreement it is and who the "
    "parties are. Use only the text given. Names must be copied exactly as written. Keep the summary to "
    "one or two simple sentences."
)

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "agreement_type": {"type": "string", "enum": AGREEMENT_TYPES},
        "parties": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "role": {"type": "string"}},
                "required": ["name", "role"],
            },
        },
        "purpose": {"type": "string"},
    },
    "required": ["agreement_type", "parties", "purpose"],
}


def _opening_text(clauses, limit: int = 3500) -> str:
    parts = []
    total = 0
    for c in clauses:
        label = c.label if c.label == "Preamble" else f"Clause {c.label}"
        piece = f"[{label}] {c.title + ': ' if c.title and c.title != c.body else ''}{c.body}"
        parts.append(piece)
        total += len(piece)
        if total > limit:
            break
    return "\n".join(parts)[:limit]


def _name_in_text(name: str, text: str) -> bool:
    words = [w for w in name.lower().replace(".", " ").split() if len(w) > 2]
    low = text.lower()
    return bool(words) and sum(w in low for w in words) / len(words) >= 0.6


def build_summary(clauses, facts: dict, llm=None) -> dict:
    full = "\n".join(c.search_text() for c in clauses)
    summary = {
        "agreement_type": facts["agreement_type_guess"],
        "parties": facts["parties_guess"],
        "purpose": "",
        "source": "rules",
    }
    if llm is not None:
        try:
            result = llm.chat_json(SUMMARY_SYSTEM, _opening_text(clauses), SUMMARY_SCHEMA)
            parties = [p for p in result.get("parties", [])
                       if p.get("name") and _name_in_text(p["name"], full)]
            llm_type = result.get("agreement_type")
            if llm_type and not (llm_type == "General Agreement" and summary["agreement_type"] != "General Agreement"):
                summary["agreement_type"] = llm_type
            if parties:
                summary["parties"] = [{"name": p["name"].strip(), "role": p.get("role", "").strip()} for p in parties[:6]]
            summary["purpose"] = str(result.get("purpose", "")).strip()
            summary["source"] = "llm+rules"
        except LLMError as exc:
            summary["llm_error"] = str(exc)

    money = facts["money"]
    key_money = {}
    for m in money:
        if m["category"] not in key_money:
            key_money[m["category"]] = m

    summary.update({
        "start_date": facts["start_date"],
        "end_date": facts["end_date"],
        "end_date_derived": facts["end_date_derived"],
        "signed_date": facts["signed_date"],
        "duration": facts["duration"],
        "notice_periods": [{"display": n["display"], "clause": n["clause"], "context": n["context"]}
                           for n in facts["notice_periods"]],
        "lock_in": facts["lock_in"]["display"] if facts.get("lock_in") else None,
        "money": money,
        "key_money": key_money,
        "clause_refs": {
            "start_date": facts.get("start_clause"),
            "end_date": facts.get("end_clause"),
            "duration": facts.get("duration_clause"),
            "lock_in": facts["lock_in"]["clause"] if facts.get("lock_in") else None,
        },
    })
    return summary
