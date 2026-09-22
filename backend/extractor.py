import io
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path


class ExtractionError(Exception):
    pass


@dataclass
class Clause:
    label: str
    title: str
    text: str
    heading: str = ""
    index: int = 0
    level: int = 1
    tags: list = field(default_factory=list)

    @property
    def body(self) -> str:
        return self.text.strip()

    def search_text(self) -> str:
        parts = [self.heading, self.title, self.text]
        seen, out = set(), []
        for p in parts:
            p = (p or "").strip()
            if p and p not in seen:
                seen.add(p)
                out.append(p)
        return "\n".join(out)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Clause":
        return cls(**d)


def extract_pdf(data: bytes) -> str:
    import pymupdf as fitz

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(f"Could not open PDF: {exc}") from exc
    pages = [page.get_text("text") for page in doc]
    doc.close()
    text = "\n".join(pages)
    if len(text.strip()) < 20:
        raise ExtractionError(
            "This PDF has no selectable text (it may be a scanned image). "
            "Please upload a text-based PDF, DOCX or TXT file."
        )
    return text


def extract_docx(data: bytes) -> str:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(f"Could not open DOCX: {exc}") from exc
    lines = []
    for block in document.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = "".join(node.text or "" for node in block.iter() if node.tag.endswith("}t"))
            lines.append(text)
        elif tag == "tbl":
            for row in block.iter():
                if row.tag.endswith("}tr"):
                    cells = []
                    for cell in row.iterchildren():
                        if cell.tag.endswith("}tc"):
                            cells.append("".join(n.text or "" for n in cell.iter() if n.tag.endswith("}t")).strip())
                    lines.append(" | ".join(c for c in cells if c))
    return "\n".join(lines)


def extract_txt(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            if enc == "utf-16" and "\x00" in text:
                continue
            return text
        except UnicodeDecodeError:
            continue
    raise ExtractionError("Could not decode the text file.")


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return extract_pdf(data)
    if ext == ".docx":
        return extract_docx(data)
    if ext == ".txt":
        return extract_txt(data)
    raise ExtractionError(f"Unsupported file type '{ext}'. Use PDF, DOCX or TXT.")


_PAGE_NOISE = [
    re.compile(r"^\s*page\s+\d+(\s+of\s+\d+)?\s*$", re.I),
    re.compile(r"^\s*-\s*\d+\s*-\s*$"),
    re.compile(r"^\s*\d+\s*/\s*\d+\s*$"),
]


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = text.replace(" ", " ").replace("​", "")
    text = re.sub(r"[‘’]", "'", text)
    text = re.sub(r"[“”]", '"', text)
    text = re.sub(r"[–—]", "-", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    lines = []
    for line in text.split("\n"):
        if any(p.match(line) for p in _PAGE_NOISE):
            continue
        lines.append(re.sub(r" {2,}", " ", line).rstrip())
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
         "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15, "XVI": 16, "XVII": 17, "XVIII": 18,
         "XIX": 19, "XX": 20}

_KEYWORD_HEAD = re.compile(
    r"^\s*(?:clause|section|article|para(?:graph)?)\s+(\d{1,3}(?:\.\d{1,3})*|[IVX]{1,5})\b[\s.:)\-]*(.*)$",
    re.I,
)
_NUM_HEAD = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})*)[.)]\s+(\S.*)$")
_NESTED_HEAD = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})+)\s+(\S.*)$")
_ROMAN_HEAD = re.compile(r"^\s*([IVX]{1,5})[.)]\s+(\S.*)$")


def _match_heading(line: str):
    for pattern in (_KEYWORD_HEAD, _NESTED_HEAD, _NUM_HEAD, _ROMAN_HEAD):
        m = pattern.match(line)
        if m:
            num, rest = m.group(1), m.group(2).strip()
            if num.upper() in ROMAN:
                num = str(ROMAN[num.upper()])
            if pattern is _NUM_HEAD and "." not in num and int(num) > 200:
                return None
            return num, rest
    return None


def _split_title(rest: str):
    if not rest:
        return "", ""
    m = re.match(r"^([A-Z][A-Za-z &/,'\-]{1,60}?)\s*[:\-]\s+(.+)$", rest)
    if m and (m.group(1).isupper() or len(m.group(1).split()) <= 6):
        return m.group(1).strip(), m.group(2).strip()
    if len(rest) <= 70 and not rest.endswith((".", ";", ",")) and (rest.isupper() or rest.istitle()):
        return rest.strip(), ""
    return "", rest


def _looks_numbered_enough(found: int) -> bool:
    return found >= 2


def segment_clauses(text: str) -> list[Clause]:
    lines = text.split("\n")
    heads = []
    for i, line in enumerate(lines):
        h = _match_heading(line)
        if h:
            heads.append((i, h[0], h[1]))
    if not _looks_numbered_enough(len(heads)):
        return _paragraph_fallback(text)

    clauses: list[Clause] = []
    preamble = "\n".join(lines[: heads[0][0]]).strip()
    if preamble:
        clauses.append(Clause(label="Preamble", title="Preamble", text=preamble, level=0))

    top_titles: dict[str, str] = {}
    used: dict[str, int] = {}
    for n, (line_no, num, rest) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        title, first = _split_title(rest)
        body_lines = [first] if first else []
        body_lines += lines[line_no + 1 : end]
        body = "\n".join(body_lines).strip()
        body = re.sub(r"\s*\n\s*(?=[a-z(])", " ", body)
        level = num.count(".") + 1
        top = num.split(".")[0]
        if level == 1 and title:
            top_titles[top] = title
        heading = "" if level == 1 else top_titles.get(top, "")
        label = num
        if label in used:
            used[label] += 1
            label = f"{num}-{used[num]}"
        else:
            used[label] = 1
        clauses.append(Clause(label=label, title=title, text=body or title, heading=heading, level=level))

    for i, c in enumerate(clauses):
        c.index = i
    return clauses


def _paragraph_fallback(text: str) -> list[Clause]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in re.split(r"(?<=[.;])\s*\n", text) if p.strip()]
    clauses = []
    for i, p in enumerate(paras, start=1):
        p = re.sub(r"\s*\n\s*", " ", p)
        clauses.append(Clause(label=f"P{i}", title="", text=p, index=i - 1))
    return clauses


def process_document(filename: str, data: bytes) -> tuple[str, list[Clause]]:
    raw = extract_text(filename, data)
    text = clean_text(raw)
    if len(text) < 30:
        raise ExtractionError("The document looks empty after extraction.")
    from .facts import mask_pii

    text, _ = mask_pii(text)
    return text, segment_clauses(text)
