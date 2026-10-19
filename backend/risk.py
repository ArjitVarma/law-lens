import re
from dataclasses import dataclass

from . import config
from .llm import LLMError


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    severity: str
    patterns: tuple
    explanation: str


RULES = [
    Rule("non_refundable_deposit", "Non-refundable deposit", "high",
         (r"non[\s-]?refundable", r"(?:deposit|advance)[^.]{0,80}(?:shall|will) not be (?:refunded|returned)",
          r"\bforfeit\w*"),
         "Part or all of the money you pay upfront may never come back to you."),
    Rule("automatic_renewal", "Automatic renewal", "medium",
         (r"auto(?:matic(?:ally)?)?[\s-]?renew\w*", r"deemed (?:to (?:have been|be) )?renewed",
          r"renew\w* automatically"),
         "The agreement continues on its own unless you remember to stop it in time, sometimes at a higher price."),
    Rule("termination_without_notice", "Termination without notice", "high",
         (r"terminat\w*[^.]{0,120}without (?:any )?(?:prior )?notice", r"with immediate effect",
          r"terminat\w*[^.]{0,60}at any time"),
         "The other side can end the agreement suddenly, leaving you little or no time to make other plans."),
    Rule("heavy_penalty", "Heavy penalty or late fee", "medium",
         (r"penalt(?:y|ies)", r"liquidated damages", r"late (?:fee|payment charge|charge)",
          r"\bfine of\b", r"\d+(?:\.\d+)?\s*%[^.]{0,30}per (?:day|week|month)", r"without any upper limit",
          r"\brepay\b[^.]{0,40}\b(?:full|entire|whole)\b"),
         "You may have to pay a large amount if something goes wrong, which may be more than the actual loss."),
    Rule("service_bond", "Service / training bond", "high",
         (r"(?:service|training|employment) bond", r"bond amount", r"minimum period of[^.]{0,40}(?:years?|months?)"),
         "You must stay for a fixed time or pay money to leave, which limits your freedom to change jobs."),
    Rule("non_compete", "Non-compete restriction", "high",
         (r"non[\s-]?compet\w*", r"shall not[^.]{0,40}(?:join|work for|be employed|engage|consult)",
          r"restrictive covenant"),
         "It tries to stop you from working with others after the agreement ends. In India such post-exit "
         "restrictions are generally not enforceable under Section 27 of the Contract Act, but they can still "
         "be used to pressure you."),
    Rule("unlimited_liability", "Unlimited or one-sided liability", "high",
         (r"unlimited liability", r"(?:fully|solely|entirely|wholly) (?:liable|responsible)",
          r"indemnif\w*[^.]{0,120}(?:any and all|all) (?:losses|claims|damages)", r"without any limit",
          r"howsoever caused"),
         "You could be held responsible for losses without any cap, even for things outside your control."),
    Rule("one_sided_amendment", "One-sided right to change terms", "medium",
         (r"reserves? the right to (?:modify|amend|change|revise|alter|vary)",
          r"(?:modify|amend|change|revise|alter)[^.]{0,60}(?:at any time|at its discretion|unilaterally)",
          r"\bunilateral\w*"),
         "One party can change the deal later without your agreement."),
    Rule("sole_discretion", "\"Sole discretion\" power", "medium",
         (r"sole (?:and absolute )?discretion", r"absolute discretion", r"decision[^.]{0,30}final and binding"),
         "One party gets to decide on its own, with no objective standard you can challenge."),
    Rule("entry_without_notice", "Entry without notice", "medium",
         (r"enter[^.]{0,60}(?:at any time|without (?:any )?(?:prior )?notice)",),
         "The owner can come into your home whenever they like, which affects your privacy."),
    Rule("one_sided_costs", "One-sided costs or work", "low",
         (r"(?:all|any) repairs?[^.]{0,80}(?:at (?:the )?\w+'?s? own cost|borne by)", r"structural repairs",
          r"at no additional cost", r"withhold[^.]{0,40}payment",
          r"without paying for work"),
         "You carry costs or work that are normally shared or paid by the other party."),
    Rule("ip_overreach", "Broad IP transfer", "medium",
         (r"pre[\s-]?existing[^.]{0,80}(?:property|owned|ownership) of the client",
          r"(?:including|all)[^.]{0,40}pre[\s-]?existing[^.]{0,80}(?:shall|will) (?:become|vest)"),
         "You may lose rights to tools or work you owned before this agreement."),
]
RULES_BY_ID = {r.id: r for r in RULES}
_COMPILED = {r.id: [re.compile(p, re.I) for p in r.patterns] for r in RULES}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def scan_clause(text: str) -> list[dict]:
    hits = []
    for rule in RULES:
        for pattern in _COMPILED[rule.id]:
            m = pattern.search(text)
            if m:
                hits.append({"rule_id": rule.id, "match": m.group(0), "span": [m.start(), m.end()]})
                break
    return hits


def find_candidates(clauses) -> list[dict]:
    candidates = []
    for c in clauses:
        if c.level == 0 and c.label == "Preamble":
            continue
        if not c.body or c.body == c.title:
            continue
        hits = scan_clause(c.body)
        if hits:
            candidates.append({"clause": c, "hits": hits})
    candidates.sort(key=lambda x: min(SEVERITY_ORDER[RULES_BY_ID[h["rule_id"]].severity] for h in x["hits"]))
    return candidates[: config.MAX_RISK_CANDIDATES]


RISK_SYSTEM = (
    "You are a careful contract reviewer helping an ordinary person in India understand an agreement. "
    "A keyword engine has flagged a clause for possible risks. For each flagged risk, decide whether the "
    "clause really contains that risk for the weaker party (tenant, employee, borrower, service provider "
    "or customer). Be strict: if the wording does not really create the risk, set is_risky to false. "
    "Severity: high = can cost a lot of money or freedom; medium = unfair but limited; low = minor. "
    "Write the explanation in simple English (1-3 short sentences) for a non-lawyer, mention the specific "
    "words of the clause, and do not give legal advice."
)


def risk_schema(rule_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "assessments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "rule_id": {"type": "string", "enum": rule_ids},
                        "is_risky": {"type": "boolean"},
                        "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                        "explanation": {"type": "string"},
                        "favours": {"type": "string"},
                    },
                    "required": ["rule_id", "is_risky", "severity", "explanation", "favours"],
                },
            }
        },
        "required": ["assessments"],
    }


def _risk_prompt(clause, hits) -> str:
    lines = [f"Clause {clause.label}" + (f" ({clause.heading or clause.title})" if (clause.heading or clause.title) else "") + ":",
             '"""', clause.body[: config.MAX_CLAUSE_CHARS_IN_PROMPT], '"""', "", "Flagged risks to check:"]
    for h in hits:
        r = RULES_BY_ID[h["rule_id"]]
        lines.append(f'- rule_id "{r.id}": {r.name} (matched words: "{h["match"]}")')
    lines.append("")
    lines.append("Return one assessment per flagged rule_id.")
    return "\n".join(lines)


def _rule_only_flag(clause, hit) -> dict:
    r = RULES_BY_ID[hit["rule_id"]]
    return {"clause": clause.label, "rule_id": r.id, "title": r.name, "severity": r.severity,
            "explanation": r.explanation, "favours": "", "matched": hit["match"], "span": hit["span"],
            "source": "rules", "confirmed": False}


def analyse_risks(clauses, llm=None) -> dict:
    candidates = find_candidates(clauses)
    flags, llm_errors, rejected = [], 0, 0
    for cand in candidates:
        clause, hits = cand["clause"], cand["hits"]
        if llm is None:
            flags += [_rule_only_flag(clause, h) for h in hits]
            continue
        rule_ids = [h["rule_id"] for h in hits]
        try:
            result = llm.chat_json(RISK_SYSTEM, _risk_prompt(clause, hits), risk_schema(rule_ids))
            by_id = {a.get("rule_id"): a for a in result.get("assessments", []) if a.get("rule_id") in rule_ids}
        except LLMError:
            llm_errors += 1
            flags += [_rule_only_flag(clause, h) for h in hits]
            continue
        for h in hits:
            a = by_id.get(h["rule_id"])
            if a is None:
                flags.append(_rule_only_flag(clause, h))
                continue
            if not a.get("is_risky"):
                rejected += 1
                continue
            r = RULES_BY_ID[h["rule_id"]]
            severity = a.get("severity") if a.get("severity") in SEVERITY_ORDER else r.severity
            flags.append({"clause": clause.label, "rule_id": r.id, "title": r.name, "severity": severity,
                          "explanation": (a.get("explanation") or r.explanation).strip(),
                          "favours": (a.get("favours") or "").strip(), "matched": h["match"], "span": h["span"],
                          "source": "llm", "confirmed": True})
    flags.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], _clause_sort_key(f["clause"])))
    counts = {s: sum(1 for f in flags if f["severity"] == s) for s in SEVERITY_ORDER}
    return {"flags": flags, "counts": counts, "candidates_checked": len(candidates),
            "rejected_by_llm": rejected, "llm_errors": llm_errors, "llm_used": llm is not None}


def _clause_sort_key(label: str):
    parts = re.findall(r"\d+", label)
    return [int(p) for p in parts] or [9999]
