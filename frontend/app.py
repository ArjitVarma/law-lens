import html
import json
import os
import re
from datetime import date
from pathlib import Path

import requests
import streamlit as st

BACKEND = os.getenv("CLAUSEGUARD_BACKEND_URL", "http://127.0.0.1:8000")
SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
DISCLAIMER = (
    "Law Lens helps you read an agreement. It is not legal advice and it can be wrong. "
    "Read the full agreement and talk to a lawyer before you sign."
)
SEVERITY = {
    "high": ("Serious", "var(--high)", ""),
    "medium": ("Check this", "var(--med)", ""),
    "low": ("Minor", "var(--low)", ""),
}
LIGHT_VARS = {
    "paper": "#F3F6F4", "sheet": "#FFFFFF", "ink": "#1F2A37", "muted": "#5B6B66", "rule": "#D5DED8",
    "rule2": "#E8EEEA", "stamp": "#2F6B52", "stampline": "#BFD3C8", "high": "#C0392B", "med": "#B7791F",
    "low": "#3B6EA8", "notes": "#FBFCFB", "notetext": "#33413C", "mark": "#FDE7A9", "markr": "#F7D4CF",
    "sel": "#FFF8E1", "selline": "#E0A800", "seltext": "#8A6A00", "pillok": "#E1EFE7", "pillpart": "#FBF3E4",
    "pillno": "#ECEFEE", "bar": "#EEF2EF", "past": "#AAB6B1", "dash": "#A9BDB2", "side": "#E9EFEB",
    "marktext": "#8FA39B",
}
DARK_VARS = {
    "paper": "#131B19", "sheet": "#1A2421", "ink": "#E4EBE7", "muted": "#9AABA4", "rule": "#2D3B36",
    "rule2": "#25312D", "stamp": "#6CC49A", "stampline": "#2F5A46", "high": "#EF7B6B", "med": "#E5B25A",
    "low": "#86B2E6", "notes": "#17201D", "notetext": "#C9D4CF", "mark": "#5C4B12", "markr": "#5E2620",
    "sel": "#2E2A14", "selline": "#E0A800", "seltext": "#E5C766", "pillok": "#1F3A2E", "pillpart": "#3A2F17",
    "pillno": "#26302C", "bar": "#25312D", "past": "#4A5A54", "dash": "#3F5249", "side": "#172120",
    "marktext": "#6E8079",
}
CATEGORY_NAMES = {
    "rent": "Rent", "security_deposit": "Security deposit", "salary": "Salary / CTC", "penalty": "Penalty or fine",
    "fee": "Fees and charges", "loan": "Loan amount", "interest": "Interest", "other": "Other amount",
}
PERIOD_NAMES = {"month": "per month", "year": "per year", "day": "per day", "week": "per week", "hour": "per hour"}

ICON_PATH = Path(__file__).resolve().parent / "assets" / "lawlens_icon.png"
st.set_page_config(page_title="Law Lens", page_icon=str(ICON_PATH) if ICON_PATH.exists() else "🔎", layout="wide")

LOGO_MARK = (
    '<svg class="cg-mark" viewBox="0 0 32 32" width="34" height="34" role="img" aria-label="Law Lens logo">'
    '<line x1="20.6" y1="20.6" x2="28" y2="28" style="stroke:var(--ink)" stroke-width="3.6" stroke-linecap="round"/>'
    '<circle cx="13.5" cy="13.5" r="10" style="fill:var(--sheet);stroke:var(--stamp)" stroke-width="2.8"/>'
    '<line x1="8.6" y1="9.6" x2="18.4" y2="9.6" style="stroke:var(--marktext)" stroke-width="1.9" stroke-linecap="round"/>'
    '<line x1="8.6" y1="13.5" x2="18.4" y2="13.5" style="stroke:var(--high)" stroke-width="2.6" stroke-linecap="round"/>'
    '<line x1="8.6" y1="17.4" x2="15" y2="17.4" style="stroke:var(--marktext)" stroke-width="1.9" stroke-linecap="round"/>'
    '</svg>'
)

CSS = """
<style>
:root{--ui:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,"Helvetica Neue",Arial,sans-serif;
--doc:Cambria,Georgia,"Times New Roman",serif}
html,body,.stApp,[data-testid="stMarkdownContainer"],button,input,textarea{font-family:var(--ui)}
[data-testid="stHeader"]{background:transparent}
.block-container{padding-top:1.6rem;max-width:1180px}
[data-testid="stSidebar"]{border-right:1px solid var(--rule)}
h1,h2,h3{color:var(--ink);letter-spacing:-0.01em}
.cg-strip{font-size:0.82rem;color:var(--muted);border-bottom:1px solid var(--rule);padding:0 0 10px;margin-bottom:22px}
.cg-strip b{color:var(--ink);font-weight:600}
.cg-brand{display:flex;align-items:center;gap:10px;font-family:var(--doc);font-weight:600;font-size:1.45rem;
letter-spacing:-0.01em;color:var(--ink);margin-bottom:4px;line-height:1}
.cg-mark{flex:none;display:block}
.cg-hero{padding:34px 0 8px}
.cg-hero h1{font-family:var(--doc);font-weight:600;font-size:2.6rem;line-height:1.12;margin:0 0 12px;max-width:16ch}
.cg-hero p{font-size:1.05rem;color:var(--muted);max-width:56ch;line-height:1.55;margin:0}
.cg-promise{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;margin:26px 0 30px;max-width:900px}
.cg-promise div{border-top:2px solid var(--ink);padding-top:10px;font-size:0.92rem;line-height:1.5;color:var(--muted)}
.cg-promise b{display:block;color:var(--ink);font-size:0.98rem;margin-bottom:2px}
.cg-head{background:var(--sheet);border:1px solid var(--rule);border-radius:4px;padding:16px 24px 14px;margin:0 0 14px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,420px);gap:8px 32px;align-items:end}
.cg-head .l{min-width:0}.cg-head .r{min-width:0}
.cg-file{font-size:0.82rem;color:var(--muted)}
.cg-head h2{font-family:var(--doc);font-size:1.75rem;font-weight:600;margin:2px 0 4px;padding:0}
.cg-verdict{font-size:1rem;color:var(--ink);margin:0 0 10px;font-weight:600}
.cg-bar{display:flex;height:8px;border-radius:4px;overflow:hidden;background:var(--bar);max-width:520px}
.cg-bar span{display:block;height:100%}
.cg-legend{display:flex;gap:18px;font-size:0.82rem;color:var(--muted);margin-top:8px;flex-wrap:wrap}
.cg-legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;vertical-align:0}
.cg-meta{font-size:0.8rem;color:var(--muted);margin-top:2px}
.cg-sheet{background:var(--sheet);border:1px solid var(--rule);border-radius:4px;padding:6px 22px;margin-bottom:16px}
.cg-sheet h3{font-size:0.95rem;font-weight:700;margin:14px 0 4px}
.cg-row{display:grid;grid-template-columns:130px 1fr auto;gap:12px;padding:10px 0;border-bottom:1px solid var(--rule2);align-items:baseline}
.cg-row:last-child{border-bottom:0}
.cg-k{color:var(--muted);font-size:0.9rem}
.cg-v{color:var(--ink);font-size:1rem;font-weight:600}
.cg-v small{font-weight:400;color:var(--muted);font-size:0.85rem;white-space:nowrap}
.cg-v small.blk{display:block;white-space:normal;margin-top:2px}
.cg-ref{font-size:0.78rem;color:var(--stamp);border:1px solid var(--stampline);border-radius:3px;padding:1px 6px;white-space:nowrap}
.cg-purpose{font-family:var(--doc);font-size:1.05rem;line-height:1.6;color:var(--ink);margin:12px 0 16px;max-width:70ch}
.cg-note-src{font-size:0.8rem;color:var(--muted);margin:4px 0 10px}
.cg-pair{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:0;background:var(--sheet);border:1px solid var(--rule);border-radius:4px;margin-bottom:6px;overflow:hidden}
.cg-pair .cg-text{padding:16px 20px;font-family:var(--doc);font-size:1rem;line-height:1.65;color:var(--ink);border-right:1px dashed var(--rule)}
.cg-pair .cg-notes{padding:14px 18px;background:var(--notes)}
.cg-lbl{font-family:var(--ui);font-size:0.8rem;color:var(--muted);font-weight:600;margin-bottom:6px}
.cg-note{border-left:3px solid;padding:2px 0 2px 12px;margin:4px 0 14px}
.cg-note:last-child{margin-bottom:4px}
.cg-note .t{font-weight:700;font-size:0.95rem;color:var(--ink)}
.cg-note .s{font-size:0.78rem;font-weight:700;margin-right:6px}
.cg-note p{font-size:0.92rem;line-height:1.5;color:var(--notetext);margin:4px 0 0}
.cg-note .f{font-size:0.8rem;color:var(--muted);margin-top:4px}
.cg-unconf{font-size:0.78rem;color:var(--muted);font-style:italic}
mark{background:var(--mark);color:inherit;padding:0 2px;border-radius:2px}
mark.r{background:var(--markr)}
.cg-doc{background:var(--sheet);border:1px solid var(--rule);border-radius:4px;padding:26px 34px 22px;max-width:860px}
.cg-cl{display:grid;grid-template-columns:64px 1fr;gap:14px;padding:9px 10px;margin:0 -10px;border-left:3px solid transparent;border-radius:2px}
.cg-cl .n{font-family:var(--ui);font-size:0.82rem;color:var(--muted);font-weight:600;padding-top:3px;text-align:right}
.cg-cl .b{font-family:var(--doc);font-size:1rem;line-height:1.65;color:var(--ink);white-space:pre-wrap}
.cg-cl .h{font-family:var(--ui);font-weight:700;font-size:0.92rem;color:var(--ink);display:block;margin-bottom:2px}
.cg-cl .pp{display:block}
.cg-cl .pp+.pp{margin-top:10px}
.cg-cl.top{margin-top:10px}
.cg-cl.top .b{font-family:var(--ui);font-weight:700;font-size:0.95rem;white-space:normal}
.cg-cl.sel{background:var(--sel);border-left-color:var(--selline)}
.cg-cl .flag{display:block;font-family:var(--ui);font-size:0.78rem;font-weight:600;margin-top:4px}
.cg-quote{background:var(--sheet);border:1px solid var(--rule);border-left:3px solid var(--stamp);border-radius:3px;padding:10px 14px;margin:8px 0;font-family:var(--doc);font-size:0.95rem;line-height:1.6}
.cg-quote .n{font-family:var(--ui);font-size:0.78rem;font-weight:700;color:var(--stamp);display:block;margin-bottom:2px}
.cg-pill{display:inline-block;font-size:0.8rem;font-weight:600;border-radius:12px;padding:2px 10px;margin-bottom:6px}
.cg-pill.ok{background:var(--pillok);color:var(--stamp)}
.cg-pill.part{background:var(--pillpart);color:var(--med)}
.cg-pill.no{background:var(--pillno);color:var(--muted)}
.cg-time{background:var(--sheet);border:1px solid var(--rule);border-radius:4px;padding:8px 22px;max-width:820px}
.cg-ev{display:grid;grid-template-columns:110px 18px 1fr;gap:12px;padding:12px 0}
.cg-ev .d{text-align:right;font-weight:700;color:var(--ink);font-size:0.95rem;line-height:1.2}
.cg-ev .d small{display:block;font-weight:400;color:var(--muted);font-size:0.78rem;margin-top:2px}
.cg-ev .dot{position:relative}
.cg-ev .dot:before{content:"";position:absolute;left:7px;top:-12px;bottom:-12px;width:2px;background:var(--rule)}
.cg-ev .dot:after{content:"";position:absolute;left:3px;top:4px;width:10px;height:10px;border-radius:50%;background:var(--sheet);border:2px solid var(--stamp)}
.cg-ev.past .dot:after{border-color:var(--past)}
.cg-ev .e{font-weight:600;color:var(--ink)}
.cg-ev .e small{display:block;font-weight:400;color:var(--muted);font-size:0.85rem;margin-top:2px;line-height:1.45}
.cg-side-status{display:flex;align-items:center;gap:8px;font-size:0.9rem;font-weight:600;color:var(--ink)}
.cg-side-status i{width:9px;height:9px;border-radius:50%;display:inline-block}
.cg-side-small{font-size:0.8rem;color:var(--muted);line-height:1.5;margin-top:6px}
.cg-foot{font-size:0.8rem;color:var(--muted);border-top:1px solid var(--rule);padding-top:12px;margin-top:34px}
[data-baseweb="tab-list"]{gap:4px;border-bottom:1px solid var(--rule)}
[data-baseweb="tab"]{font-weight:600;padding:8px 14px}
[data-testid="stFileUploaderDropzone"]{background:var(--sheet);border:1.5px dashed var(--dash);border-radius:4px}
.stButton button,.stDownloadButton button{border-radius:4px;font-weight:600}
.stButton button:focus-visible,.stDownloadButton button:focus-visible{outline:2px solid var(--stamp);outline-offset:2px}
[data-testid="stChatMessage"]{background:transparent}
#cg-theme-btn{position:fixed;top:10px;right:60px;z-index:999990;width:36px;height:36px;padding:0;
display:inline-flex;align-items:center;justify-content:center;color:var(--ink);background:var(--sheet);
border:1px solid var(--rule);border-radius:50%;cursor:pointer}
#cg-theme-btn[data-mode="light"]{color:var(--med)}
#cg-theme-btn[data-mode="dark"]{color:var(--seltext)}
#cg-theme-btn:hover{border-color:var(--stamp);color:var(--stamp)}
#cg-theme-btn:focus-visible{outline:2px solid var(--stamp);outline-offset:2px}
html.cg-switching [data-testid="stMainMenuPopover"]{opacity:0!important}
@media print{#cg-theme-btn{display:none}}
[data-testid="stSidebar"] [class*="st-key-del_"] button{color:var(--muted);min-height:2.2rem;padding:0 4px}
[data-testid="stSidebar"] [class*="st-key-del_"] button:hover{color:var(--high)}
[data-testid="stSidebar"] .st-key-clear_all button{color:var(--muted);font-size:0.85rem}
[data-testid="stSidebar"] .st-key-clear_all button:hover{color:var(--high)}
[data-testid="stSidebar"] [class*="st-key-recent_"] button p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (max-width:900px){.cg-head{grid-template-columns:1fr}}
@media (max-width:760px){
.cg-pair{grid-template-columns:1fr}.cg-pair .cg-text{border-right:0;border-bottom:1px dashed var(--rule)}
.cg-row{grid-template-columns:1fr auto}.cg-row .cg-k{grid-column:1/-1}
.cg-promise{grid-template-columns:1fr}.cg-hero h1{font-size:2rem}
.cg-doc{padding:18px 16px}.cg-cl{grid-template-columns:44px 1fr}
.cg-ev{grid-template-columns:84px 18px 1fr}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style>
"""


def current_theme() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


def var_block(selector: str, values: dict) -> str:
    return selector + "{" + "".join(f"--{k}:{v};" for k, v in values.items()) + "}"


def theme_css(mode: str) -> str:
    start = DARK_VARS if mode == "dark" else LIGHT_VARS
    return (var_block(":root", start) + var_block(':root[data-cg-theme="light"]', LIGHT_VARS)
            + var_block(':root[data-cg-theme="dark"]', DARK_VARS))


THEME_WATCHER = """
<script>
(function () {
  const doc = window.parent && window.parent.document ? window.parent.document : document;
  function luminance(rgb) {
    const m = rgb.match(/\\d+(\\.\\d+)?/g);
    if (!m || m.length < 3) return 1;
    return (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255;
  }
  let sync = function () {
    const app = doc.querySelector('[data-testid="stApp"]');
    if (!app) return;
    const mode = luminance(getComputedStyle(app).backgroundColor) < 0.5 ? "dark" : "light";
    if (doc.documentElement.getAttribute("data-cg-theme") !== mode) {
      doc.documentElement.setAttribute("data-cg-theme", mode);
    }
  };
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  async function waitFor(fn, tries) {
    for (let i = 0; i < (tries || 40); i++) { const v = fn(); if (v) return v; await wait(50); }
    return null;
  }
  function press(el) {
    ["pointerdown", "mousedown", "pointerup", "mouseup", "click"].forEach(function (t) {
      const Ev = t.indexOf("pointer") === 0 && window.PointerEvent ? PointerEvent : MouseEvent;
      el.dispatchEvent(new Ev(t, {bubbles: true, cancelable: true, view: window, button: 0}));
    });
  }
  function popover() { return doc.querySelector('[data-testid="stMainMenuPopover"]'); }
  async function switchTheme() {
    const current = doc.documentElement.getAttribute("data-cg-theme") || "light";
    const target = current === "dark" ? "Light" : "Dark";
    const menu = doc.querySelector('[data-testid="stMainMenuButton"]');
    if (!menu) return;
    doc.documentElement.classList.add("cg-switching");
    try {
      if (!popover()) press(menu);
      const item = await waitFor(function () {
        return doc.querySelector('[data-testid="stMainMenuItem-theme-' + target + '"]');
      });
      if (item) press(item);
      await wait(80);
      if (popover()) press(menu);
      await wait(80);
      if (popover()) doc.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
    } finally {
      setTimeout(function () { doc.documentElement.classList.remove("cg-switching"); sync(); }, 120);
    }
  }
  const SUN = '\\x3csvg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">\\x3ccircle cx="12" cy="12" r="4.2"/>\\x3cpath d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.3 5.3l1.6 1.6M17.1 17.1l1.6 1.6M5.3 18.7l1.6-1.6M17.1 6.9l1.6-1.6"/>\\x3c/svg>';
  const MOON = '\\x3csvg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">\\x3cpath d="M20.2 14.6A8.4 8.4 0 0 1 9.4 3.8a8.6 8.6 0 1 0 10.8 10.8z"/>\\x3c/svg>';
  function label() {
    const btn = doc.getElementById("cg-theme-btn");
    if (!btn) return;
    const dark = doc.documentElement.getAttribute("data-cg-theme") === "dark";
    const mode = dark ? "dark" : "light";
    if (btn.getAttribute("data-mode") === mode) return;
    btn.setAttribute("data-mode", mode);
    btn.innerHTML = dark ? MOON : SUN;
    const tip = dark ? "Dark mode is on. Click for light mode" : "Light mode is on. Click for dark mode";
    btn.setAttribute("aria-label", tip);
    btn.setAttribute("title", tip);
  }
  function ensureButton() {
    if (doc.getElementById("cg-theme-btn")) return;
    const btn = doc.createElement("button");
    btn.id = "cg-theme-btn";
    btn.type = "button";
    btn.addEventListener("click", switchTheme);
    doc.body.appendChild(btn);
    label();
  }
  const baseSync = sync;
  sync = function () { baseSync(); ensureButton(); label(); };
  sync();
  if (!doc.documentElement.__cgThemeWatch) {
    doc.documentElement.__cgThemeWatch = true;
    new MutationObserver(function () { sync(); }).observe(doc.head, {childList: true, subtree: true, characterData: true});
    setInterval(function () { sync(); }, 700);
  }
})();
</script>
"""

st.markdown(CSS.replace("</style>", "") + theme_css(current_theme()) + "</style>", unsafe_allow_html=True)


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""))


def show(*parts: str) -> None:
    st.markdown("".join(parts), unsafe_allow_html=True)


def api(method: str, path: str, **kwargs):
    try:
        r = requests.request(method, BACKEND + path, timeout=kwargs.pop("timeout", 900), **kwargs)
    except requests.ConnectionError:
        st.error(f"The Law Lens backend is not running at {BACKEND}. Start it with run_backend.bat, then reload this page.")
        st.stop()
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise RuntimeError(detail)
    return r


@st.cache_data(ttl=15, show_spinner=False)
def get_health():
    try:
        return requests.get(BACKEND + "/health", timeout=10).json()
    except Exception as exc:
        return {"ok": False, "backend_down": True, "error": str(exc)}


def highlight(text: str, terms, cls: str = "") -> str:
    safe = esc(text)
    words = sorted({t.strip() for t in terms if t and len(t.strip()) > 2}, key=len, reverse=True)
    if not words:
        return safe
    pattern = re.compile(r"(?<![\w])(" + "|".join(re.escape(esc(w)) for w in words) + r")(?![\w])", re.I)
    tag = f'<mark class="{cls}">' if cls else "<mark>"
    marked = pattern.sub(lambda m: tag + m.group(1) + "</mark>", safe)
    return re.sub(r"</mark>(\s+(?:(?:the|of|a|an|to|is|if|in|on|by|and|or)\s+)*)" + re.escape(tag), r"\1", marked)


def clause_name(label: str) -> str:
    if label == "Preamble":
        return "Preamble"
    if label.startswith("P") and label[1:].isdigit():
        return f"Paragraph {label[1:]}"
    return f"Clause {label}"


def ref(label) -> str:
    return f'<span class="cg-ref">{esc(clause_name(label))}</span>' if label else ""


def nice_date(iso, fmt="%d %b %Y"):
    if not iso:
        return None
    return date.fromisoformat(iso).strftime(fmt)


def answer_terms(answer: str):
    stop = {"this", "that", "with", "will", "shall", "from", "your", "clause", "they", "have", "must", "which"}
    return [w for w in re.findall(r"[A-Za-z0-9₹,./-]+", re.sub(r"\[[^\]]*\]", "", answer))
            if len(w) > 3 and w.lower() not in stop]


def init_state():
    for key, value in {"doc_id": None, "analysis": None, "chats": {}, "explanations": {}, "upload_key": None,
                       "selected_clause": None, "uploader_nonce": 0, "confirm_clear": False,
                       "flash": None}.items():
        st.session_state.setdefault(key, value)


def load_analysis(doc_id: str, refresh: bool = False):
    with st.spinner("Reading the agreement on your laptop. The first time can take a minute."):
        try:
            st.session_state.analysis = api("GET", f"/analysis/{doc_id}", params={"refresh": refresh}).json()
            st.session_state.doc_id = doc_id
        except RuntimeError as exc:
            st.error(f"Could not analyse the agreement: {exc}")


def upload_bytes(name: str, data: bytes):
    try:
        info = api("POST", "/upload", files={"file": (name, data)}).json()
    except RuntimeError as exc:
        st.error(f"Could not read {name}: {exc}")
        return
    st.session_state.selected_clause = None
    load_analysis(info["doc_id"])


def explain(clause_label: str):
    key = (st.session_state.doc_id, clause_label)
    if key in st.session_state.explanations:
        return st.session_state.explanations[key]
    with st.spinner(f"Explaining {clause_name(clause_label).lower()}..."):
        try:
            result = api("POST", "/explain", json={"doc_id": st.session_state.doc_id, "clause": clause_label}).json()
        except RuntimeError as exc:
            st.error(str(exc))
            return None
    st.session_state.explanations[key] = result
    return result


def show_explanation(result):
    if not result:
        return
    points = "".join(f"<li>{esc(p)}</li>" for p in result.get("key_points", []))
    watch = result.get("watch_out", "")
    watch_html = (f'<p style="margin:8px 0 0"><b>Be careful:</b> {esc(watch)}</p>'
                  if watch and watch.lower().strip(". ") != "nothing unusual" else "")
    show('<div class="cg-quote" style="border-left-color:var(--low)">',
         '<span class="n" style="color:var(--low)">In simple words</span>',
         f'{esc(result["plain_explanation"])}',
         f'<ul style="margin:8px 0 0 18px;padding:0">{points}</ul>' if points else "",
         watch_html, "</div>")
    st.caption("Written by the AI from the clause above. Check it against the clause text.")


def explain_toggle(label: str, key: str):
    cached = st.session_state.explanations.get((st.session_state.doc_id, label))
    if cached:
        show_explanation(cached)
    elif st.button("Explain in simple words", key=key):
        show_explanation(explain(label))


def reset_uploaders():
    st.session_state.uploader_nonce += 1
    st.session_state.upload_key = None


def forget_locally(doc_id: str):
    st.session_state.chats.pop(doc_id, None)
    st.session_state.explanations = {k: v for k, v in st.session_state.explanations.items() if k[0] != doc_id}
    if st.session_state.doc_id == doc_id:
        st.session_state.analysis = None
        st.session_state.doc_id = None
        st.session_state.selected_clause = None
        reset_uploaders()


def delete_one(doc_id: str, name: str):
    try:
        r = requests.delete(f"{BACKEND}/documents/{doc_id}", timeout=30)
        if r.status_code not in (200, 404):
            raise RuntimeError(r.json().get("detail", r.text))
        st.session_state.flash = ("ok", f"Removed {name}")
    except Exception as exc:
        st.session_state.flash = ("error", f"Could not remove {name}: {exc}")
        return
    forget_locally(doc_id)


def clear_everything():
    st.session_state.confirm_clear = False
    try:
        r = requests.delete(f"{BACKEND}/documents", timeout=60)
        r.raise_for_status()
        n = r.json().get("deleted", 0)
        st.session_state.flash = ("ok", f"Removed {n} agreement{'s' if n != 1 else ''}")
    except Exception as exc:
        st.session_state.flash = ("error", f"Could not clear the list: {exc}")
        return
    st.session_state.chats = {}
    st.session_state.explanations = {}
    st.session_state.analysis = None
    st.session_state.doc_id = None
    st.session_state.selected_clause = None
    reset_uploaders()


def ask_clear(flag: bool):
    st.session_state.confirm_clear = flag


def recent_list(docs):
    st.markdown("**Recent agreements**")
    for d in docs[:12]:
        is_open = d["doc_id"] == st.session_state.doc_id
        name_col, del_col = st.columns([6, 1], vertical_alignment="center", gap="small")
        if name_col.button(d["filename"], key="recent_" + d["doc_id"], width="stretch",
                           type="primary" if is_open else "secondary",
                           help="This agreement is open" if is_open else "Open this agreement"):
            if not is_open:
                load_analysis(d["doc_id"])
                st.rerun()
        del_col.button("", key="del_" + d["doc_id"], icon=":material/delete:", type="tertiary",
                       help=f"Remove {d['filename']}", on_click=delete_one, args=(d["doc_id"], d["filename"]))
    if st.session_state.confirm_clear:
        n = len(docs)
        st.warning(f"Remove all {n} saved agreement{'s' if n != 1 else ''}? Their analyses, explanations "
                   "and chats will be deleted from this laptop.")
        yes, no = st.columns(2)
        yes.button("Remove all", key="clear_yes", type="primary", on_click=clear_everything, width="stretch")
        no.button("Cancel", key="clear_no", on_click=ask_clear, args=(False,), width="stretch")
    else:
        st.button("Clear all", key="clear_all", type="tertiary", icon=":material/delete_sweep:",
                  on_click=ask_clear, args=(True,), help="Remove every saved agreement, analysis and chat")


def sidebar(health):
    with st.sidebar:
        show(f'<div class="cg-brand">{LOGO_MARK}<span>Law Lens</span></div>')
        st.caption("Reads agreements on this laptop only.")
        if health.get("backend_down"):
            show('<div class="cg-side-status"><i style="background:var(--high)"></i>Backend not running</div>',
                 '<div class="cg-side-small">Start run_backend.bat, then reload this page.</div>')
        elif health.get("ok"):
            show('<div class="cg-side-status"><i style="background:var(--stamp)"></i>Local AI ready</div>',
                 f'<div class="cg-side-small">Model {esc(health["llm_model"])}<br>'
                 f'Search {esc(health["embed_model"])}<br>{esc(health.get("ram_gb", "?"))} GB RAM</div>')
        else:
            show('<div class="cg-side-status"><i style="background:var(--med)"></i>AI is offline</div>',
                 f'<div class="cg-side-small">Facts and rule-based flags still work. {esc(health.get("error", ""))}</div>')
        st.divider()
        try:
            docs = requests.get(BACKEND + "/documents", timeout=5).json()
        except Exception:
            docs = []
        if st.session_state.analysis:
            st.markdown("**Open another agreement**")
            side_file = st.file_uploader("Upload another agreement", type=["pdf", "docx", "txt"],
                                         key=f"side_upload_{st.session_state.uploader_nonce}",
                                         label_visibility="collapsed")
            handle_upload(side_file)
            st.divider()
        if docs:
            recent_list(docs)
            st.divider()
        elif st.session_state.confirm_clear:
            st.session_state.confirm_clear = False
        show('<div class="cg-side-small">Your file never leaves this computer. Law Lens, Ollama and the '
             'search index all run on 127.0.0.1, and it works with Wi-Fi turned off.</div>')


def empty_state():
    show('<div class="cg-hero"><h1>Read your agreement before you sign it.</h1>',
         '<p>Upload a rental agreement, job offer, NDA, service contract or loan agreement. Law Lens pulls out '
         'the dates and amounts, marks the clauses that work against you, and answers your questions with the '
         'exact clause it used.</p></div>')
    show('<div class="cg-promise">',
         '<div><b>Stays on your laptop</b>No upload to any server. PAN and Aadhaar numbers are hidden.</div>',
         '<div><b>Every answer shows its clause</b>If the agreement does not say it, you are told so.</div>',
         '<div><b>Exact numbers</b>Rent, deposits and dates are copied from the text, never guessed.</div>',
         '</div>')


def sample_buttons():
    samples = sorted(p for p in SAMPLES_DIR.glob("*.txt")) if SAMPLES_DIR.exists() else []
    if not samples:
        return
    st.caption("No agreement at hand? Try a sample.")
    names = {"rental_agreement_bhopal.txt": "Rental agreement", "job_offer_letter.txt": "Job offer letter",
             "freelance_service_agreement.txt": "Freelance contract"}
    cols = st.columns(len(samples) + 2)
    for col, p in zip(cols, samples):
        if col.button(names.get(p.name, p.stem), key="sample_" + p.name, width="stretch"):
            upload_bytes(p.name, p.read_bytes())
            st.rerun()


def header(a):
    s = a["summary"]
    counts = a["risks"]["counts"]
    high, med, low = counts.get("high", 0), counts.get("medium", 0), counts.get("low", 0)
    total = high + med + low
    if total == 0:
        verdict = "No risky clauses were found. Still read the full agreement before signing."
    elif high:
        other = med + low
        verdict = (f"{high} serious clause{'s' if high != 1 else ''}"
                   + (f" and {other} other{'s' if other != 1 else ''}" if other else "")
                   + " need your attention.")
    else:
        verdict = f"{total} clause{'s' if total != 1 else ''} worth checking. None look serious."
    bar = "".join(f'<span style="width:{100 * n / total:.1f}%;background:{SEVERITY[k][1]}"></span>'
                  for k, n in (("high", high), ("medium", med), ("low", low)) if n) if total else ""
    legend = "".join(f'<span><i style="background:{SEVERITY[k][1]}"></i>{SEVERITY[k][0]} {n}</span>'
                     for k, n in (("high", high), ("medium", med), ("low", low)))
    meta = []
    if not a["llm_used"]:
        meta.append("The AI was offline, so flags come from keyword rules only")
    if a.get("cached"):
        meta.append("Opened from cache")
    else:
        meta.append(f"Analysed in {a.get('seconds', 0)} s")
    show('<div class="cg-head"><div class="l">',
         f'<div class="cg-file">{esc(a["filename"])}</div>',
         f'<h2>{esc(s["agreement_type"])}</h2>',
         f'<div class="cg-meta">{esc(". ".join(meta))}.</div></div><div class="r">',
         f'<p class="cg-verdict">{esc(verdict)}</p>',
         f'<div class="cg-bar">{bar}</div><div class="cg-legend">{legend}</div>' if total else "",
         '</div></div>')


def tab_summary(a):
    s = a["summary"]
    refs = s.get("clause_refs", {})
    if s.get("purpose"):
        show(f'<p class="cg-purpose">{esc(s["purpose"])}</p>')
    left, right = st.columns([1, 1], gap="medium")
    with left:
        rows = []
        for p in s["parties"]:
            rows.append(("<span class='cg-k'>" + esc(p.get("role") or "Party") + "</span>", esc(p["name"]), ""))
        end = nice_date(s["end_date"])
        if end and s.get("end_date_derived"):
            end_html = f'{esc(end)} <small class="blk">worked out from the start date and term</small>'
        else:
            end_html = esc(end or "Not stated")
        rows += [
            ("<span class='cg-k'>Starts</span>", esc(nice_date(s["start_date"]) or "Not stated"), ref(refs.get("start_date"))),
            ("<span class='cg-k'>Ends</span>", end_html, ref(refs.get("end_date"))),
            ("<span class='cg-k'>Length</span>", esc(s.get("duration") or "Not stated"), ref(refs.get("duration"))),
        ]
        if s.get("lock_in"):
            rows.append(("<span class='cg-k'>Lock-in</span>", esc(s["lock_in"]), ref(refs.get("lock_in"))))
        for n in s["notice_periods"]:
            rows.append(("<span class='cg-k'>Notice period</span>", esc(n["display"]), ref(n["clause"])))
        if s.get("signed_date"):
            rows.append(("<span class='cg-k'>Signed on</span>", esc(nice_date(s["signed_date"])), ""))
        show('<div class="cg-sheet"><h3>Who and when</h3>',
             "".join(f'<div class="cg-row">{k}<span class="cg-v">{v}</span>{r}</div>' for k, v, r in rows),
             '</div>')
    with right:
        if s["money"]:
            items = []
            for m in s["money"]:
                per = PERIOD_NAMES.get(m["period"], "")
                items.append(f'<div class="cg-row"><span class="cg-k">{esc(CATEGORY_NAMES.get(m["category"], "Amount"))}</span>'
                             f'<span class="cg-v">{esc(m["display"])} <small>{esc(per)}</small></span>{ref(m["clause"])}</div>')
            show('<div class="cg-sheet"><h3>Money</h3>', "".join(items), '</div>')
        else:
            show('<div class="cg-sheet"><h3>Money</h3><div class="cg-row"><span class="cg-k">No amounts found</span></div></div>')
    show('<div class="cg-note-src">Dates and amounts are copied from the agreement text by rules, not by the AI.</div>')


def tab_risks(a):
    risks = a["risks"]
    by_label = {c["label"]: c for c in a["clauses"]}
    if not risks["flags"]:
        st.success("No risky clauses were found. Still read the full agreement before signing.")
        return
    chosen = st.segmented_control("Show", ["All", "Serious", "Check this", "Minor"], default="All",
                                  key="risk_filter", label_visibility="collapsed")
    wanted = {"All": {"high", "medium", "low"}, "Serious": {"high"}, "Check this": {"medium"}, "Minor": {"low"}}
    wanted = wanted.get(chosen or "All")
    groups: dict[str, list] = {}
    for f in risks["flags"]:
        if f["severity"] in wanted:
            groups.setdefault(f["clause"], []).append(f)
    if not groups:
        st.info("Nothing at this level.")
    if risks["llm_used"] and risks.get("rejected_by_llm"):
        st.caption(f"The AI checked every keyword match and dropped {risks['rejected_by_llm']} that were not really risky.")
    elif not risks["llm_used"]:
        st.caption("The AI was offline, so these come from keyword rules only and have not been confirmed.")
    for label, flags in groups.items():
        clause = by_label.get(label)
        if not clause:
            continue
        tone = "r" if any(f["severity"] == "high" for f in flags) else ""
        head = clause.get("heading") or clause.get("title") or ""
        notes = []
        for f in flags:
            name, colour, _ = SEVERITY[f["severity"]]
            notes.append(f'<div class="cg-note" style="border-color:{colour}">'
                         f'<div><span class="s" style="color:{colour}">{name}</span><span class="t">{esc(f["title"])}</span></div>'
                         f'<p>{esc(f["explanation"])}</p>'
                         + (f'<div class="f">Favours: {esc(f["favours"])}</div>' if f.get("favours") else "")
                         + ("" if f["confirmed"] else '<div class="cg-unconf">Keyword match, not checked by the AI</div>')
                         + '</div>')
        show('<div class="cg-pair"><div class="cg-text">',
             f'<div class="cg-lbl">{esc(clause_name(label))}{(", " + esc(head.capitalize())) if head else ""}</div>',
             highlight(clause["text"], [f["matched"] for f in flags], tone),
             '</div><div class="cg-notes">', "".join(notes), '</div></div>')
        explain_toggle(label, key=f"exp_risk_{label}")


def tab_agreement(a):
    clauses = a["clauses"]
    labels = [c["label"] for c in clauses]
    flags = {}
    for f in a["risks"]["flags"]:
        cur = flags.get(f["clause"])
        if cur is None or ["high", "medium", "low"].index(f["severity"]) < ["high", "medium", "low"].index(cur[0]):
            flags[f["clause"]] = (f["severity"], f["title"])
    c1, c2 = st.columns([2, 1])
    q = c1.text_input("Find in the agreement", placeholder="Try deposit, notice or penalty")
    pickable = [l for l in labels if not (next(c for c in clauses if c["label"] == l)["text"]
                                          == next(c for c in clauses if c["label"] == l)["title"])]
    current = st.session_state.selected_clause
    sel = c2.selectbox("Explain a clause", pickable, index=pickable.index(current) if current in pickable else None,
                       placeholder="Choose a clause",
                       format_func=lambda l: clause_name(l) + (" (flagged)" if l in flags else ""))
    st.session_state.selected_clause = sel
    if sel:
        sc = next(c for c in clauses if c["label"] == sel)
        show(f'<div class="cg-quote" style="border-left-color:var(--selline)"><span class="n" style="color:var(--seltext)">'
             f'{esc(clause_name(sel))}</span>{esc(sc["text"])}</div>')
        explain_toggle(sel, key="exp_clause_" + sel)
        st.write("")
    terms = q.split() if q else []
    shown = [c for c in clauses if not q or all(t.lower() in c["text"].lower() for t in terms)]
    if q:
        st.caption(f"{len(shown)} of {len(clauses)} clauses contain “{q}”.")
    parts = ['<div class="cg-doc">']
    for c in shown:
        is_title_only = c["text"] == c["title"] and c["level"] == 1
        cls = "cg-cl" + (" top" if is_title_only else "") + (" sel" if c["label"] == sel else "")
        style = ""
        flag_html = ""
        if c["label"] in flags and c["label"] != sel:
            sev, title = flags[c["label"]]
            style = f' style="border-left-color:{SEVERITY[sev][1]}"'
            flag_html = f'<span class="flag" style="color:{SEVERITY[sev][1]}">{SEVERITY[sev][0]}: {esc(title)}</span>'
        elif c["label"] in flags:
            sev, title = flags[c["label"]]
            flag_html = f'<span class="flag" style="color:{SEVERITY[sev][1]}">{SEVERITY[sev][0]}: {esc(title)}</span>'
        number = "" if c["label"] == "Preamble" else esc(c["label"])
        title = f'<span class="h">{esc(c["title"])}</span>' if c["title"] and not is_title_only and c["label"] != "Preamble" else ""
        paras = [p.strip() for p in re.split(r"\n\s*\n+", c["text"]) if p.strip()]
        body = "".join(f'<span class="pp">{highlight(p, terms)}</span>' for p in paras)
        parts.append(f'<div class="{cls}"{style}><div class="n">{number}</div><div class="b">{title}'
                     f'{body}{flag_html}</div></div>')
    parts.append("</div>")
    show("".join(parts))


def render_answer(msg, by_label):
    status = msg.get("status")
    pills = {"verified": ("ok", "Checked against the agreement"),
             "partial": ("part", "Partly checked. Parts that did not match the agreement were removed"),
             "not_found": ("no", "Not in the agreement"),
             "error": ("no", "Could not answer")}
    if status in pills:
        cls, text = pills[status]
        show(f'<span class="cg-pill {cls}">{esc(text)}</span>')
    st.markdown(re.sub(r"\s*\[(?:Clause|Section|Paragraph)?\s*[^\]]*\]", "", msg["content"]).strip()
                if status in ("verified", "partial") else msg["content"])
    cited = [c["label"] for c in msg.get("citations", []) if c.get("supported")]
    for label in cited:
        if label in by_label:
            c = by_label[label]
            show(f'<div class="cg-quote"><span class="n">{esc(clause_name(label))}</span>'
                 f'{highlight(c["text"], answer_terms(msg["content"]))}</div>')
    if msg.get("removed"):
        with st.expander("What was removed and why"):
            for r in msg["removed"]:
                st.caption("Could not be matched to the cited clause: " + r["sentence"])


def tab_ask(a, health):
    by_label = {c["label"]: c for c in a["clauses"]}
    chat = st.session_state.chats.setdefault(a["doc_id"], [])
    if not health.get("ok"):
        st.warning("Questions need the local AI model. " + (health.get("error") or ""))
    box = st.container()
    typed = st.chat_input("Ask about this agreement")
    with box:
        picked = None
        if not chat and not typed:
            st.caption("Ask in your own words. Each answer shows the clause it came from, and Law Lens checks "
                       "that clause before showing you anything.")
            examples = ["How much is the deposit and when do I get it back?", "How much notice do I need to give?",
                        "Does it renew on its own?", "What happens if I pay late?"]
            cols = st.columns(2)
            for i, ex in enumerate(examples):
                if cols[i % 2].button(ex, key="ex_" + ex, width="stretch"):
                    picked = ex
        for msg in chat:
            with st.chat_message(msg["role"], avatar="🙂" if msg["role"] == "user" else "🛡️"):
                if msg["role"] == "user":
                    st.markdown(msg["content"])
                else:
                    render_answer(msg, by_label)
        question = typed or picked
        if question:
            ask(question, chat, a, by_label)


def ask(question, chat, a, by_label):
    chat.append({"role": "user", "content": question})
    with st.chat_message("user", avatar="🙂"):
        st.markdown(question)
    history = []
    for i in range(0, len(chat) - 1, 2):
        if chat[i]["role"] == "user" and i + 1 < len(chat) and chat[i + 1]["role"] == "assistant":
            history.append({"q": chat[i]["content"], "a": chat[i + 1]["content"]})
    with st.chat_message("assistant", avatar="🔎"):
        placeholder = st.empty()
        streamed, final = "", None
        try:
            with requests.post(BACKEND + "/ask", json={"doc_id": a["doc_id"], "question": question,
                                                       "history": history[-2:]},
                               stream=True, timeout=(10, 900)) as r:
                if r.status_code >= 400:
                    raise RuntimeError(r.json().get("detail", r.text))
                for line in r.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    event = json.loads(line)
                    if event["type"] == "retrieved":
                        placeholder.caption("Reading " + ", ".join(clause_name(c["label"]).lower()
                                                                   for c in event["clauses"]) + "...")
                    elif event["type"] == "token":
                        streamed += event["text"]
                        placeholder.markdown(streamed + " ▌")
                    elif event["type"] == "final":
                        final = event
                    elif event["type"] == "error":
                        raise RuntimeError(event["message"])
        except (RuntimeError, requests.RequestException) as exc:
            placeholder.error(f"Could not answer: {exc}")
            chat.append({"role": "assistant", "content": f"Could not answer: {exc}", "status": "error"})
            return
        placeholder.empty()
        msg = {"role": "assistant", "content": final["answer"], "status": final["status"],
               "citations": final.get("citations", []), "removed": final.get("removed", [])}
        render_answer(msg, by_label)
        chat.append(msg)
    st.rerun()


def tab_dates(a):
    events = a.get("key_dates", [])
    if not events:
        st.info("No dates were found in this agreement.")
        return
    today = date.today()
    rows = []
    for e in events:
        d = date.fromisoformat(e["date"])
        past = d < today and not e.get("rrule")
        when = d.strftime("%d %b") + f"<small>{d.year}</small>"
        if e.get("rrule"):
            when = f"Day {d.day}<small>every month</small>"
        clause = f" ({esc(clause_name(e['clause']))})" if e.get("clause") else ""
        detail = e["description"].split(" Based on:")[0]
        rows.append(f'<div class="cg-ev{" past" if past else ""}"><div class="d">{when}</div><div class="dot"></div>'
                    f'<div class="e">{esc(e["title"])}<small>{esc(detail)}{clause}</small></div></div>')
    show('<div class="cg-time">', "".join(rows), "</div>")
    st.write("")
    try:
        ics = api("GET", f"/export-dates/{a['doc_id']}").content
        name = re.sub(r"[^A-Za-z0-9_-]", "_", a["filename"].rsplit(".", 1)[0]) + "_dates.ics"
        st.download_button("Add these dates to my calendar (.ics)", ics, file_name=name, mime="text/calendar",
                           type="primary")
        st.caption("Each event has a reminder one day before. Works with Google Calendar, Outlook and phone calendars.")
    except RuntimeError as exc:
        st.error(str(exc))


def handle_upload(uploaded):
    if uploaded is None:
        return
    key = (uploaded.name, uploaded.size)
    if st.session_state.upload_key != key:
        st.session_state.upload_key = key
        upload_bytes(uploaded.name, uploaded.getvalue())
        st.rerun()


def main():
    try:
        run()
    finally:
        st.html(THEME_WATCHER, unsafe_allow_javascript=True)


def run():
    init_state()
    if st.session_state.flash:
        kind, text = st.session_state.flash
        st.session_state.flash = None
        st.toast(text, icon=":material/check_circle:" if kind == "ok" else ":material/error:")
    health = get_health()
    sidebar(health)
    show('<div class="cg-strip"><b>Not legal advice.</b> Law Lens can be wrong. Read the full agreement '
         'and talk to a lawyer before you sign.</div>')

    a = st.session_state.analysis
    if not a:
        empty_state()
        handle_upload(st.file_uploader("Upload an agreement as PDF, DOCX or TXT", type=["pdf", "docx", "txt"],
                                       key=f"main_upload_{st.session_state.uploader_nonce}"))
        sample_buttons()
        show(f'<div class="cg-foot">{esc(DISCLAIMER)}</div>')
        return

    header(a)
    n_flags = len(a["risks"]["flags"])
    t1, t2, t3, t4, t5 = st.tabs(["Summary", f"Risks ({n_flags})", "Agreement", "Ask a question", "Key dates"])
    with t1:
        tab_summary(a)
    with t2:
        tab_risks(a)
    with t3:
        tab_agreement(a)
    with t4:
        tab_ask(a, health)
    with t5:
        tab_dates(a)
    left, right = st.columns([5, 1])
    with right:
        if st.button("Analyse again", help="Ignore the saved result and run the analysis again"):
            load_analysis(a["doc_id"], refresh=True)
            st.rerun()
    show(f'<div class="cg-foot">{esc(DISCLAIMER)}</div>')


main()
