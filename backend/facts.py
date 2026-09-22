import re
from datetime import date, datetime

from dateutil.relativedelta import relativedelta

PAN_RE = re.compile(r"\b([A-Z]{3}[ABCFGHLJPTK][A-Z])(\d{4})([A-Z])\b")
AADHAAR_RE = re.compile(r"(?<!\d)(?<!\d[,.])([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?!\d|[,.]\d)")


def mask_pii(text: str) -> tuple[str, dict]:
    counts = {"pan": 0, "aadhaar": 0}

    def pan_sub(m):
        counts["pan"] += 1
        return "XXXXX" + "XX" + m.group(2)[2:] + m.group(3)

    def aadhaar_sub(m):
        counts["aadhaar"] += 1
        return "XXXX XXXX " + m.group(3)

    text = PAN_RE.sub(pan_sub, text)
    text = AADHAAR_RE.sub(aadhaar_sub, text)
    return text, counts


UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
SCALES = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
          "lacs": 100_000, "crore": 10_000_000, "crores": 10_000_000, "million": 1_000_000}


def words_to_number(words: str) -> int | None:
    tokens = re.findall(r"[a-z]+", words.lower())
    tokens = [t for t in tokens if t not in ("and", "only", "rupees", "rupee", "inr", "rs")]
    if not tokens:
        return None
    total, current = 0, 0
    for t in tokens:
        if t in UNITS:
            current += UNITS[t]
        elif t == "hundred":
            current = max(current, 1) * 100
        elif t in SCALES:
            total += max(current, 1) * SCALES[t]
            current = 0
        else:
            return None
    return total + current


CURRENCY = r"(?:₹|rs\.?|inr|rupees?)"
NUMBER = r"(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d+))?"
UNIT = r"(?:\s*(lakhs?|lacs?|crores?|cr\b|thousand|k\b))?"
MULT = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "crore": 10_000_000,
        "crores": 10_000_000, "cr": 10_000_000, "thousand": 1_000, "k": 1_000}

MONEY_PATTERNS = [
    re.compile(CURRENCY + r"\s*" + NUMBER + UNIT + r"\s*(?:/-)?", re.I),
    re.compile(NUMBER + UNIT + r"\s*(?:/-|\s(?:rupees|inr)\b)", re.I),
]
WORD_NUM = r"(?:(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakhs?|lacs?|crores?|and)[\s-]*)+"
MONEY_WORDS = re.compile(r"\brupees\s+(" + WORD_NUM + r")(?:only)?", re.I)

MONEY_CATEGORIES = [
    ("security_deposit", r"security deposit|refundable deposit|\bdeposit\b|advance"),
    ("rent", r"\brent\b|rental|licen[cs]e fee"),
    ("salary", r"salary|ctc|cost to company|compensation|stipend|remuneration|gross pay|basic pay|bonus"),
    ("penalty", r"penalt|fine\b|liquidated damages|late (?:fee|payment|charge)|damages|bond"),
    ("loan", r"loan|principal|emi|borrow"),
    ("interest", r"interest"),
    ("fee", r"\bfees?\b|charges?|maintenance|brokerage|commission|\bcost\b|instal?ments?"),
]

PERIOD_RE = re.compile(r"^\W{0,3}(?:\([^)]*\)\s*)?(?:only\)?\s*)?(per|a|every|each|/)\s*(month|annum|year|day|week|hour)", re.I)


def _to_amount(num: str, dec: str | None, unit: str | None) -> float:
    value = float(num.replace(",", "") + ("." + dec if dec else ""))
    if unit:
        value *= MULT.get(unit.lower(), 1)
    return value


def format_inr(value: float) -> str:
    n = int(round(value))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return "₹" + s


def _context(text: str, start: int, end: int, before: int = 90, after: int = 50) -> str:
    left = text[max(0, start - before) : start]
    cut = max(left.rfind(". "), left.rfind("\n"), left.rfind("; "))
    if cut != -1:
        left = left[cut + 1 :]
    return (left + text[start:end] + text[end : end + after]).strip()


def _categorise(ctx: str, categories, mode: str = "nearest") -> str:
    low = ctx.lower()
    if mode == "priority":
        for name, pattern in categories:
            if re.search(pattern, low):
                return name
        return "other"
    best, best_end = "other", -1
    for name, pattern in categories:
        for m in re.finditer(pattern, low):
            if m.end() > best_end:
                best, best_end = name, m.end()
    return best


def extract_money(text: str, clause_label: str = "") -> list[dict]:
    hits = []
    spans = []
    for pattern in MONEY_PATTERNS:
        for m in pattern.finditer(text):
            if any(s <= m.start() < e for s, e in spans):
                continue
            try:
                value = _to_amount(m.group(1), m.group(2), m.group(3))
            except (ValueError, IndexError):
                continue
            if value < 1:
                continue
            spans.append((m.start(), m.end()))
            hits.append((m.start(), m.end(), value, m.group(0).strip()))
    for m in MONEY_WORDS.finditer(text):
        if any(s <= m.start() < e or s <= m.end() - 1 < e for s, e in spans):
            continue
        value = words_to_number(m.group(1))
        if value:
            spans.append((m.start(), m.end()))
            hits.append((m.start(), m.end(), float(value), m.group(0).strip()))

    hits.sort()
    results, seen = [], set()
    for start, end, value, raw in hits:
        ctx = _context(text, start, end)
        before_ctx = _context(text, start, start, before=90, after=0)
        category = _categorise(before_ctx, MONEY_CATEGORIES)
        if category == "other":
            category = _categorise(ctx, MONEY_CATEGORIES)
        pm = PERIOD_RE.search(text[end : end + 60])
        period = None
        if pm:
            period = {"annum": "year"}.get(pm.group(2).lower(), pm.group(2).lower())
        key = (clause_label, round(value))
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "category": category,
            "amount": value,
            "display": format_inr(value),
            "period": period,
            "raw": raw,
            "clause": clause_label,
            "context": ctx,
        })
    return results


MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE_PATTERNS = [
    re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s*(?:day\s+of\s+)?" + MONTHS + r",?\s*\d{4}\b", re.I),
    re.compile(r"\b" + MONTHS + r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s*\d{4}\b", re.I),
    re.compile(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}\b"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
]

DATE_CATEGORIES = [
    ("start", r"\bcommenc\w*|\beffective\b|\bstart\w*|\bbegin\w*|\bfrom\b|\bjoining\b|\bjoin\b|with effect"),
    ("end", r"\bexpir\w*|\bend\b|\bending\b|\buntil\b|\btill\b|\bterminat\w*|\bupto\b|\bup to\b|\bto\b"),
    ("signed", r"\bexecuted\b|\bsigned\b|\bdate[d:]?|\bmade on\b|\bentered into( on)?\b|\bon this\b"),
    ("deadline", r"\bon or before\b|\blast date\b|\bdeadline\b|\baccept\w*|\bby\b|\bdue\b"),
]


def parse_date(s: str) -> date | None:
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s, flags=re.I)
    s = re.sub(r"\bday\s+of\s+", "", s, flags=re.I).strip()
    try:
        import dateparser

        d = dateparser.parse(s, settings={"DATE_ORDER": "DMY", "PREFER_DAY_OF_MONTH": "first",
                                          "REQUIRE_PARTS": ["day", "month", "year"]},
                             languages=["en"])
        if d:
            return d.date()
    except Exception:
        pass
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.replace(",", ""), fmt).date()
        except ValueError:
            continue
    return None


def extract_dates(text: str, clause_label: str = "") -> list[dict]:
    found, spans = [], []
    for pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            if any(s <= m.start() < e for s, e in spans):
                continue
            d = parse_date(m.group(0))
            if not d or not (1950 <= d.year <= 2100):
                continue
            spans.append((m.start(), m.end()))
            before = _context(text, m.start(), m.start(), before=70, after=0)
            found.append({
                "category": _categorise(before, DATE_CATEGORIES),
                "date": d.isoformat(),
                "raw": m.group(0),
                "clause": clause_label,
                "context": _context(text, m.start(), m.end()),
                "_pos": m.start(),
            })
    found.sort(key=lambda x: x["_pos"])
    for f in found:
        f.pop("_pos")
    return found


NUM_WORDS = {k: v for k, v in UNITS.items() if 0 < v <= 90}
DURATION_RE = re.compile(
    r"\b(?:(\d{1,3})|(" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r"))"
    r"(?:\s*\(\s*(\d{1,3})\s*\))?\s*(?:calendar\s+|working\s+|business\s+|clear\s+)?"
    r"(days?|weeks?|months?|years?)\b",
    re.I,
)

DURATION_CATEGORIES = [
    ("lock_in", r"lock[\s-]?in"),
    ("notice_period", r"\bnotice\b|non[\s-]?renewal"),
    ("probation", r"probation"),
    ("non_compete", r"non[\s-]?compet|shall not (?:directly or indirectly )?(?:join|work|engage)|restrictive"),
    ("service_bond", r"\bbond\b|serve the company|minimum period"),
    ("confidentiality", r"confidential"),
    ("payment_due", r"\bwithin\b|\bdue\b|\bpay\w*|\brefund\w*|\binvoice"),
    ("term", r"\bterm\b|\btenure\b|\bduration\b|\bvalid\b|\btenancy\b|\blease\b|licen[cs]e|\bemployment\b|\bagreement\b|\brenew\w*"),
]
HEADING_ONLY = {"non_compete", "service_bond", "confidentiality", "probation", "lock_in", "notice_period"}
AGE_RE = re.compile(r"\b(?:aged?|age of)\s*(?:about|around|approx\.?|approximately)?\s*$", re.I)


def _nearest_category(text: str, start: int, end: int, categories, before: int = 50, after: int = 30) -> str:
    lo = max(0, start - before)
    window = text[lo : end + after].lower()
    s, e = start - lo, end - lo
    best, best_dist = "other", None
    for rank, (name, pattern) in enumerate(categories):
        for m in re.finditer(pattern, window):
            if m.end() <= s:
                dist = s - m.end()
            elif m.start() >= e:
                dist = m.start() - e
            else:
                dist = 0
            if best_dist is None or dist < best_dist:
                best, best_dist = name, dist
    return best


def extract_durations(text: str, clause_label: str = "", heading: str = "") -> list[dict]:
    out = []
    for m in DURATION_RE.finditer(text):
        n = int(m.group(1) or m.group(3) or NUM_WORDS.get((m.group(2) or "").lower(), 0))
        if n <= 0:
            continue
        if AGE_RE.search(text[max(0, m.start() - 20) : m.start()]):
            continue
        unit = m.group(4).lower().rstrip("s")
        ctx = _context(text, m.start(), m.end(), before=80, after=40)
        category = _nearest_category(text, m.start(), m.end(), DURATION_CATEGORIES)
        if category in ("term", "other", "payment_due") and heading:
            from_heading = _categorise(heading, DURATION_CATEGORIES, mode="priority")
            if from_heading in HEADING_ONLY:
                category = from_heading
        out.append({
            "category": category,
            "value": n,
            "unit": unit,
            "display": f"{n} {unit}{'s' if n != 1 else ''}",
            "raw": m.group(0),
            "clause": clause_label,
            "context": ctx,
        })
    return out


PAY_DAY_RE = re.compile(
    r"(?:on or before|by|before|on)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+)?of\s+(?:each|every)\s+(?:calendar\s+|english\s+)?month",
    re.I,
)


def extract_payment_days(text: str, clause_label: str = "", money: list | None = None) -> list[dict]:
    out = []
    known = [x["category"] for x in (money or []) if x["clause"] == clause_label and x["category"] != "other"]
    for m in PAY_DAY_RE.finditer(text):
        day = int(m.group(1))
        if 1 <= day <= 31:
            ctx = _context(text, m.start(), m.end(), before=120, after=30)
            what = known[0] if known else _categorise(ctx, MONEY_CATEGORIES)
            out.append({"day": min(day, 28), "raw": m.group(0), "clause": clause_label, "context": ctx, "what": what})
    return out


AGREEMENT_TYPES = [
    ("Rental / Lease Agreement", r"\brent|tenant|landlord|lessor|lessee|licensor|licensee|leave and licen[cs]e|premises|tenancy"),
    ("Job Offer / Employment Agreement", r"employ|offer letter|salary|ctc|designation|joining|probation|appointment"),
    ("Non-Disclosure Agreement (NDA)", r"non[\s-]?disclosure|confidential information|disclosing party|receiving party"),
    ("Loan Agreement", r"\bloan|borrower|lender|emi\b|repayment|principal amount"),
    ("Service Agreement", r"service provider|services|deliverables|statement of work|client|consultant|vendor"),
]


def guess_agreement_type(text: str) -> str:
    low = text.lower()
    head = low[:1500]
    scores = []
    for name, pattern in AGREEMENT_TYPES:
        score = len(re.findall(pattern, low)) + 3 * len(re.findall(pattern, head))
        scores.append((score, name))
    scores.sort(reverse=True)
    return scores[0][1] if scores and scores[0][0] > 0 else "General Agreement"


ROLE_RE = re.compile(
    r"\((?:hereinafter|herein|hereafter)[^)]*?(?:referred to as|called|known as)\s+(?:the\s+)?[\"']?([A-Z][A-Za-z ]{1,30}?)[\"']?\s*(?:[,)]|which|and\b)"
)
HONORIFIC = re.compile(r"^(?:mr|mrs|ms|miss|shri|smt|m/s|dr|sri|kumari)\.?$", re.I)
NAME_JOINERS = {"of", "and", "&", "the", "pvt.", "pvt", "ltd", "ltd.", "llp", "private", "limited"}


def _name_like(chunk: str) -> bool:
    words = chunk.split()
    if not (1 <= len(words) <= 8):
        return False
    if HONORIFIC.match(words[0]) and len(words) >= 2:
        return all(w[0].isupper() for w in words[1:])
    if len(words) < 2:
        return False
    return all(w[0].isupper() or w.lower() in NAME_JOINERS for w in words) and words[0][0].isupper()


def extract_parties(text: str) -> list[dict]:
    head = text[:4000]
    parties = []
    for m in ROLE_RE.finditer(head):
        before = head[: m.start()]
        boundaries = [before.rfind("\n"), before.rfind("; ")]
        boundaries += [b.end() - 1 for b in re.finditer(r"(?<=[a-z]{3})\. ", before)][-1:]
        start = max(boundaries)
        for kw in (" between ", " BETWEEN ", " and ", " AND "):
            start = max(start, before.rfind(kw) + len(kw) - 1 if before.rfind(kw) != -1 else -1)
        segment = before[start + 1 :]
        name = ""
        for chunk in segment.split(","):
            chunk = chunk.strip()
            if _name_like(chunk):
                name = chunk
                break
        role = m.group(1).strip().title()
        if name and not any(p["role"] == role for p in parties):
            parties.append({"name": name, "role": role})
    if not parties:
        m = re.search(r"\bbetween\s+(.{3,120}?)\s+and\s+(.{3,120}?)[.,\n]", head, re.I | re.S)
        if m:
            parties = [{"name": m.group(1).strip(), "role": "Party 1"},
                       {"name": m.group(2).strip(), "role": "Party 2"}]
    return parties


def _first(items, category):
    for it in items:
        if it["category"] == category:
            return it
    return None


def _add(d: date, value: int, unit: str) -> date:
    return d + relativedelta(**{unit + "s": value}) if unit != "week" else d + relativedelta(weeks=value)


def extract_facts(clauses) -> dict:
    money, dates, durations, paydays = [], [], [], []
    for c in clauses:
        text = c.search_text()
        clause_money = extract_money(text, c.label)
        money += clause_money
        dates += extract_dates(text, c.label)
        durations += extract_durations(text, c.label, heading=c.heading or c.title)
        paydays += extract_payment_days(text, c.label, clause_money)

    full = "\n".join(c.search_text() for c in clauses)
    start = _first(dates, "start")
    end = _first(dates, "end")
    signed = _first(dates, "signed")
    term = _first(durations, "term")
    notice = [d for d in durations if d["category"] == "notice_period"]
    lock_in = _first(durations, "lock_in")

    start_date = date.fromisoformat(start["date"]) if start else None
    end_date = date.fromisoformat(end["date"]) if end else None
    derived_end = False
    if start_date and not end_date and term:
        end_date = _add(start_date, term["value"], term["unit"]) - relativedelta(days=1)
        derived_end = True
    if start_date and end_date and end_date < start_date:
        end_date, derived_end = None, False

    duration_display = term["display"] if term else None
    if not duration_display and start_date and end_date:
        rd = relativedelta(end_date + relativedelta(days=1), start_date)
        months = rd.years * 12 + rd.months
        duration_display = f"{months} months" if months else f"{(end_date - start_date).days + 1} days"

    return {
        "agreement_type_guess": guess_agreement_type(full),
        "parties_guess": extract_parties(full),
        "start_date": start_date.isoformat() if start_date else None,
        "start_clause": start["clause"] if start else None,
        "end_date": end_date.isoformat() if end_date else None,
        "end_clause": (end["clause"] if end else (term["clause"] if term else None)),
        "end_date_derived": derived_end,
        "signed_date": signed["date"] if signed else None,
        "duration": duration_display,
        "duration_clause": term["clause"] if term else None,
        "notice_periods": notice,
        "lock_in": lock_in,
        "money": money,
        "dates": dates,
        "durations": durations,
        "payment_days": paydays,
    }
