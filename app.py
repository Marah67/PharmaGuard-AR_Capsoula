from __future__ import annotations

import html
import json
import os
import sys
import tempfile
from datetime import datetime, date
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
from langgraph.types import Command

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

# تحميل .env إن وُجد
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from agent import build_graph
from manual_entry import CONFIDENCE_LABELS, FORM_OPTIONS, build_manual_entry

# ---------------------------------------------------------------------------
# إعدادات الصفحة
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="PharmaGuard-AR | Capsoula",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# التصميم المخصص (CSS) — RTL + تدرجات الأزرق فقط
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap');

    :root {
        --b950: #06172e; --b900: #0a2450; --b800: #0f357a; --b700: #1549a8;
        --b600: #1d63d8; --b500: #3b82f6; --b300: #93c5fd; --b200: #bfdbfe;
        --b100: #dbeafe; --b50: #eff6ff; --page: #f5f9ff;
        --grad: linear-gradient(135deg, var(--b900), var(--b600));
    }

    html, body { direction: rtl; text-align: right; }
    .stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button,
    .stApp h1, .stApp h2, .stApp h3, .stApp li {
        font-family: 'IBM Plex Sans Arabic', sans-serif;
    }
    .stApp { background: linear-gradient(180deg, var(--b100) 0, var(--page) 340px); color: var(--b950); }
    header[data-testid="stHeader"] { background: transparent; }
    .block-container { max-width: 1180px; padding-top: 3.5rem; }
    pre, code, [data-testid="stJson"] { direction: ltr; text-align: left; }

    /* الترويسة */
    .hero-banner {
        background:
            radial-gradient(ellipse at 50% -40%, rgba(147,197,253,0.45), transparent 65%),
            linear-gradient(120deg, var(--b950) 0%, var(--b800) 50%, var(--b700) 100%);
        padding: 3rem 2rem; border-radius: 22px; margin-bottom: 1.4rem; text-align: center;
        box-shadow: 0 22px 45px -22px rgba(10, 36, 80, 0.6);
    }
    .hero-banner .hero-title {
        text-align: center; direction: ltr; color: #fff;
        font-size: clamp(1.9rem, 5vw, 2.9rem); font-weight: 700; margin: 0; padding: 0;
    }
    .hero-title a, [data-testid="stHeaderActionElements"] { display: none !important; }
    .stApp .hero-subtitle {
        color: var(--b100); font-size: 1.05rem; margin: 0.6rem auto 0; max-width: 620px; text-align: center;
    }

    /* عناوين الأقسام */
    .section-title {
        font-size: 1.12rem; font-weight: 700; color: var(--b900);
        background: linear-gradient(270deg, var(--b100), rgba(219,234,254,0));
        border-right: 4px solid var(--b600); border-radius: 8px;
        padding: 0.65rem 1rem; margin: 1.4rem 0 0.8rem;
    }

    /* المؤشرات */
    .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 1rem; margin: 1rem 0 1.4rem; }
    .kpi-card { border-radius: 16px; padding: 1.1rem 1.3rem; color: #fff; }
    .kpi-card.ok   { background: linear-gradient(135deg, #1d63d8, #2f78ee); }
    .kpi-card.info { background: linear-gradient(135deg, #1549a8, #1d63d8); }
    .kpi-card.warn { background: linear-gradient(135deg, #06172e, #0f357a); }
    .kpi-card.alt  { background: linear-gradient(135deg, #0f357a, #1549a8); }
    .kpi-label { font-size: 0.88rem; color: var(--b100); }
    .kpi-value { font-size: 2.1rem; font-weight: 700; line-height: 1.3; }
    @media (max-width: 700px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }

    .alt-card {
        background: linear-gradient(270deg, var(--b50), #fff); border: 1px solid var(--b200);
        border-right: 4px solid var(--b700); border-radius: 10px;
        padding: 0.85rem 1rem; margin-bottom: 0.65rem;
    }

    /* الأزرار */
    .stButton button, .stDownloadButton button, .stFormSubmitButton button, .stLinkButton a {
        border-radius: 10px; font-weight: 600; min-height: 2.8rem;
        background: #fff; color: var(--b800); border: 1px solid var(--b200);
    }
    .stButton button:hover, .stDownloadButton button:hover, .stLinkButton a:hover {
        background: var(--b50); color: var(--b900); border-color: var(--b500);
    }
    button[kind="primary"], button[kind="primaryFormSubmit"],
    button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {
        background: var(--grad) !important; color: #fff !important; border: none !important;
    }
    button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover { filter: brightness(1.12); }
    button:disabled { opacity: 0.5; }
    button:focus-visible { outline: 3px solid var(--b500) !important; outline-offset: 2px; }

    /* النماذج والحقول */
    [data-testid="stForm"], [data-testid="stExpander"] details {
        background: #fff; border: 1px solid var(--b200); border-radius: 14px;
    }
    [data-testid="stForm"] { padding: 1.4rem; box-shadow: 0 12px 30px -22px rgba(10,36,80,0.4); }
    [data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
        background: var(--b50) !important; border-color: var(--b200) !important; border-radius: 10px;
    }
    [data-baseweb="input"] input, [data-baseweb="textarea"] textarea { background: transparent; }
    [data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within { border-color: var(--b600) !important; }
    [data-testid="stFileUploader"] section { background: var(--b50); border: 1px dashed var(--b500); border-radius: 12px; }
    [data-baseweb="tag"] { background: var(--b700) !important; }

    /* التنبيهات: كلها أزرق، والتمييز بالدرجة */
    [data-testid="stAlert"] > div, [data-testid="stAlertContainer"] {
        background: var(--b50) !important; color: var(--b900) !important;
        border: 1px solid var(--b200); border-radius: 12px;
    }
    [data-testid="stAlert"] p, [data-testid="stAlert"] svg { color: inherit !important; }
    [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {
        background: var(--b100) !important; border: 1px solid var(--b600); border-right-width: 6px;
    }
    [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {
        background: linear-gradient(135deg, var(--b950), var(--b800)) !important; color: #fff !important;
    }

    /* إزالة خطوط الإطار الفاتحة وشريط Streamlit العلوي */
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
    [data-testid="stMainBlockContainer"], header[data-testid="stHeader"] {
        border: none !important; outline: none !important; box-shadow: none !important;
    }
    [data-testid="stDecoration"], [data-testid="stAppDeployButton"],
    section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
    [data-testid="stExpandSidebarButton"] { display: none !important; }

    /* لوحة الإعدادات */
    [data-testid="stPopoverBody"] h3 { font-size: 1.1rem; color: var(--b800); padding: 0.2rem 0; }
    [data-testid="stPopoverBody"] {
        direction: rtl; text-align: right; min-width: min(380px, 92vw);
        border: 1px solid var(--b200); border-radius: 16px;
        box-shadow: 0 24px 50px -20px rgba(10,36,80,0.45);
    }

    .footer-note {
        text-align: center; color: var(--b800); font-size: 0.82rem;
        padding-top: 1rem; border-top: 1px solid var(--b200); margin-top: 2rem;
    }
    .empty-state {
        text-align: center; padding: 2rem 1rem; color: var(--b800);
        background: var(--b50); border: 1px dashed var(--b300); border-radius: 12px;
    }
    .log-level-info, .log-level-warn, .log-level-error, .log-level-debug,
    .log-decision-approved, .log-decision-rejected, .log-decision-edited {
        display: inline-block; padding: 0.1rem 0.8rem; border-radius: 999px; font-weight: 600;
    }
    .log-level-info, .log-level-debug { background: var(--b50); color: var(--b700); }
    .log-level-warn, .log-decision-edited { background: var(--b200); color: var(--b900); }
    .log-level-error, .log-decision-rejected { background: var(--b950); color: #fff; }
    .log-decision-approved { background: var(--b600); color: #fff; }

    /* ===== الطبقة النهائية ===== */
    .stApp {
        background:
            radial-gradient(900px 420px at 85% -5%, rgba(59,130,246,0.22), transparent 70%),
            radial-gradient(700px 380px at 5% 10%, rgba(147,197,253,0.30), transparent 70%),
            var(--page);
    }
    .hero-banner {
        padding: 3.4rem 2rem 2.8rem; border: 1px solid rgba(147,197,253,0.35);
        background:
            url("data:image/svg+xml,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20viewBox%3D%270%200%201100%20300%27%20fill%3D%27none%27%20stroke%3D%27%23bfdbfe%27%20stroke-width%3D%272%27%3E%3Cpath%20opacity%3D%27.35%27%20d%3D%27M0%20255H330l18-30%2022%2055%2024-85%2024%2075%2016-15H650l18-30%2022%2055%2024-85%2024%2075%2016-15H1100%27/%3E%3Cg%20opacity%3D%27.22%27%3E%3Crect%20x%3D%2760%27%20y%3D%2755%27%20width%3D%27130%27%20height%3D%2752%27%20rx%3D%2726%27%20transform%3D%27rotate%28-32%20125%2081%29%27/%3E%3Cpath%20d%3D%27M125%2055v52%27%20transform%3D%27rotate%28-32%20125%2081%29%27/%3E%3Crect%20x%3D%27915%27%20y%3D%2780%27%20width%3D%27130%27%20height%3D%2752%27%20rx%3D%2726%27%20transform%3D%27rotate%2835%20980%20106%29%27/%3E%3Cpath%20d%3D%27M980%2080v52%27%20transform%3D%27rotate%2835%20980%20106%29%27/%3E%3Ccircle%20cx%3D%27235%27%20cy%3D%27160%27%20r%3D%2720%27/%3E%3Ccircle%20cx%3D%27870%27%20cy%3D%2745%27%20r%3D%2714%27/%3E%3C/g%3E%3C/svg%3E") center / cover no-repeat,
            radial-gradient(ellipse at 50% -30%, rgba(96,165,250,0.55), transparent 65%),
            linear-gradient(125deg, var(--b950) 0%, var(--b800) 55%, var(--b600) 100%);
    }
    .hero-chips { display: flex; justify-content: center; flex-wrap: wrap; gap: 0.6rem; margin-top: 1.5rem; }
    .hero-chips span {
        color: #fff; font-size: 0.86rem; font-weight: 500; padding: 0.35rem 1rem; border-radius: 999px;
        background: rgba(255,255,255,0.10); border: 1px solid rgba(191,219,254,0.35);
    }

    /* شريط الخطوات */
    .st-key-steps {
        background: rgba(255,255,255,0.85); border: 1px solid var(--b200); border-radius: 18px;
        padding: 0.5rem; box-shadow: 0 16px 34px -24px rgba(10,36,80,0.5);
    }
    .st-key-steps button { border-color: transparent !important; min-height: 3.2rem; border-radius: 12px; }

    .section-title {
        display: flex; align-items: center; gap: 0.7rem; background: none; border: none;
        padding: 0; margin: 2rem 0 0.8rem; font-size: 1.3rem;
    }
    .section-title::before {
        content: ""; width: 0.5rem; height: 1.7rem; border-radius: 99px;
        background: linear-gradient(180deg, var(--b500), var(--b900));
    }
    .section-title::after {
        content: ""; flex: 1; height: 1px; background: linear-gradient(270deg, var(--b200), transparent);
    }
    [data-testid="stCaptionContainer"] { text-align: right; width: 100%; }
    [data-testid="stForm"] { border-radius: 20px; padding: 1.8rem; box-shadow: 0 30px 60px -38px rgba(10,36,80,0.55); }
    .stButton button, .stFormSubmitButton button, .stDownloadButton button {
        transition: transform .15s ease, box-shadow .15s ease;
    }
    button[kind="primary"], button[kind="primaryFormSubmit"] { box-shadow: 0 10px 22px -12px rgba(21,73,168,0.9); }
    .stButton button:hover:enabled, .stFormSubmitButton button:hover:enabled { transform: translateY(-1px); }
    .stFormSubmitButton button { min-width: 220px; }
    .kpi-card { box-shadow: 0 18px 30px -20px rgba(10,36,80,0.7); }
    @media (prefers-reduced-motion: reduce) { .stApp button { transition: none !important; } }

    .rej-banner { display:flex; flex-direction:column; gap:4px; background:linear-gradient(135deg,#0a2450,#1d63d8);
        color:#fff; border-radius:14px; padding:14px 18px; margin-bottom:12px; }
    .rej-banner b, .rej-banner span { color:#fff; }
    .rej-card { background:#fff; border:1px solid #bfdbfe; border-right:6px solid #1549a8; border-radius:14px;
        padding:14px 18px; margin-bottom:12px; box-shadow:0 4px 14px rgba(10,36,80,.08); color:#06172e; }
    .rej-head { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px; }
    .rej-badge { background:#dbeafe; color:#0f357a; border-radius:999px; padding:2px 12px; font-size:.8rem; font-weight:700; }
    .rej-title { font-weight:700; color:#0a2450; }
    .rej-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin-bottom:10px; }
    .rej-label { display:block; font-size:.75rem; color:#1549a8; }
    .rej-value { display:block; font-size:.92rem; overflow-wrap:anywhere; }
    .rej-reason { background:#eff6ff; border-radius:10px; padding:8px 12px; overflow-wrap:anywhere; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# تهيئة حالة الجلسة (Session State)
# ---------------------------------------------------------------------------
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "streamlit-session"
if "graph" not in st.session_state:
    st.session_state.graph = None
if "paused" not in st.session_state:
    st.session_state.paused = False
if "last_values" not in st.session_state:
    st.session_state.last_values = {}
if "manual_entries" not in st.session_state:
    st.session_state.manual_entries = []
if "pending_manual_duplicate" not in st.session_state:
    st.session_state.pending_manual_duplicate = None
if "current_step" not in st.session_state:
    st.session_state.current_step = 0
if "logs_page" not in st.session_state:
    st.session_state.logs_page = 0
if "confirm_clear_logs" not in st.session_state:
    st.session_state.confirm_clear_logs = False
if "session_ui_logs" not in st.session_state:
    st.session_state.session_ui_logs = []


def _sync_approved_entries() -> None:
    """يحمّل الإدخالات المعتمدة من SQLite (تبقى بعد إعادة تشغيل التطبيق)."""
    try:
        import db as dbmod
        db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
        dbmod.init_db(db_path)
        rows = dbmod.get_manual_review_queue(status="approved", limit=1000, path=db_path)
    except Exception as exc:
        st.warning(f"تعذر تحميل الإدخالات المعتمدة: {exc}")
        return
    hidden = st.session_state.setdefault("hidden_manual_ids", set())
    known = {e.get("db_id") for e in st.session_state.manual_entries}
    for row in reversed(rows):
        if row["id"] in known or row["id"] in hidden:
            continue
        keys = ("item_name", "item_code", "active_ingredient", "strength", "dosage_form",
                "quantity", "sales_quantity", "branch", "inventory_date")
        entry = {k: row.get(k) for k in keys}
        entry.update(data_confidence=row.get("confidence"), db_id=row["id"], review_status="approved")
        st.session_state.manual_entries.append(entry)


_sync_approved_entries()


def _section(title: str) -> None:
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)


def _go_step(step_index: int) -> None:
    st.session_state.current_step = step_index
    st.rerun()


def _save_upload(uploaded, suffix: str) -> str | None:
    if uploaded is None:
        return None
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded.getvalue())
    tmp.close()
    return tmp.name


def _append_ui_log(level: str, message: str, source: str = "ui", details: dict | None = None) -> None:
    """سجل جلسة محلي اختياري (لا يغيّر منطق الوكيل)."""
    st.session_state.session_ui_logs.append({
        "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "level": level.upper(),
        "source": source,
        "message": message,
        "details": details,
    })


# ---------------------------------------------------------------------------
# عارض السجلات — يعتمد على جدول decisions الفعلي في db.py
# شكل السجل: {id, item_code, item_name, decision, approver, ts_utc, details}
# + سجلات جلسة اختيارية (step_log / session_ui_logs)
# ---------------------------------------------------------------------------
LOGS_PAGE_SIZE = 25
DECISION_LABELS = {
    "approved": "موافق",
    "rejected": "رفض",
    "edited": "تعديل",
}


def _load_decision_logs(limit: int = 500) -> list[dict]:
    """يقرأ من SQLite عبر db.get_decisions — الشكل الفعلي في المشروع."""
    try:
        import db as dbmod
        db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
        dbmod.init_db(db_path)
        rows = dbmod.get_decisions(limit=limit, path=db_path)
        out = []
        for r in rows:
            out.append({
                "id": r.get("id"),
                "ts": r.get("ts_utc") or "",
                "level": "INFO",
                "source": "decisions",
                "message": (
                    f"قرار [{DECISION_LABELS.get(r.get('decision'), r.get('decision'))}] "
                    f"على «{r.get('item_name') or r.get('item_code') or '—'}» "
                    f"بواسطة {r.get('approver') or '—'}"
                ),
                "decision": r.get("decision"),
                "item_code": r.get("item_code"),
                "item_name": r.get("item_name"),
                "approver": r.get("approver"),
                "details": r.get("details"),
                "raw": dict(r),
            })
        return out
    except Exception as exc:
        return [{
            "id": None,
            "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "level": "ERROR",
            "source": "db",
            "message": f"تعذر تحميل سجل القرارات: {exc}",
            "decision": None,
            "item_code": None,
            "item_name": None,
            "approver": None,
            "details": None,
            "raw": {"error": str(exc)},
        }]


def _load_session_step_logs() -> list[dict]:
    """تحويل step_log الخاص بالجلسة إلى نفس الشكل للعرض."""
    rows = []
    for i, line in enumerate(st.session_state.get("step_log") or []):
        level = "WARN" if "⏸" in str(line) or "توقف" in str(line) else "INFO"
        rows.append({
            "id": f"step-{i}",
            "ts": "",
            "level": level,
            "source": "agent_steps",
            "message": str(line),
            "decision": None,
            "item_code": None,
            "item_name": None,
            "approver": None,
            "details": None,
            "raw": {"line": line},
        })
    return rows


def _parse_decision_details(details) -> dict:
    """يفكّك details إلى حقول واضحة: reason, alternative, status, note."""
    out = {
        "reason": "",
        "alternative": "",
        "status": "",
        "note": "",
        "raw": str(details or "").strip(),
    }
    if details is None:
        return out
    text = str(details).strip()
    if not text:
        return out

    marker = "سبب الرفض:"
    if marker in text:
        out["reason"] = text.split(marker, 1)[1].strip()
        out["note"] = text
        return out

    if text.startswith("{") or text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                out["alternative"] = str(
                    data.get("alternative")
                    or data.get("commercial_name")
                    or data.get("alt")
                    or ""
                ).strip()
                out["status"] = str(data.get("status") or "").strip()
                out["note"] = str(data.get("note") or "").strip()
                out["reason"] = str(
                    data.get("rejection_reason")
                    or data.get("reason")
                    or data.get("note")
                    or ""
                ).strip()
                return out
        except Exception:
            pass

    out["reason"] = text
    out["note"] = text
    return out


def _current_proposal_map(values: dict) -> dict[str, dict]:
    """
    خريطة الاسم (lower) → معلومات الاقتراح الحالي في هذه الجلسة:
    original_name, current_alternatives (قائمة أسماء), generic, strength, form
    """
    mapping: dict[str, dict] = {}

    for item in values.get("alternatives") or []:
        orig = str(item.get("original_name") or "").strip()
        if not orig:
            continue
        cands = item.get("candidates") or []
        alt_names = [
            str(c.get("commercial_name") or "").strip()
            for c in cands
            if str(c.get("commercial_name") or "").strip()
        ]
        info = {
            "original_name": orig,
            "current_alternatives": alt_names,
            "generic_name": item.get("generic_name") or "",
            "strength": item.get("strength") or "",
            "dosage_form": item.get("dosage_form") or "",
            "status": item.get("status") or "",
        }
        mapping[orig.lower()] = info
        for a in alt_names:
            mapping[a.lower()] = {**info, "matched_as": "alternative", "matched_alt": a}

    for s in values.get("shortages") or []:
        if not s.get("below_threshold"):
            continue
        orig = str(s.get("original_name") or "").strip()
        if not orig:
            continue
        if orig.lower() not in mapping:
            mapping[orig.lower()] = {
                "original_name": orig,
                "current_alternatives": [],
                "generic_name": s.get("generic_name") or "",
                "strength": s.get("strength") or "",
                "dosage_form": s.get("dosage_form") or "",
                "status": "",
            }
    return mapping


def _previous_rejections_for_current_order(values: dict) -> list[dict]:
    """
    يبحث في سجل decisions عن رفض سابق يخص أصناف/بدائل الطلب الحالي.
    يُرجع قائمة مفصّلة لعرض «شو انرفض بالضبط».
    """
    proposal_map = _current_proposal_map(values or {})
    names = set(proposal_map.keys())
    if not names:
        return []

    try:
        import db as dbmod
        db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
        dbmod.init_db(db_path)
        rows = dbmod.get_decisions(limit=500, path=db_path)
    except Exception:
        return []

    found: list[dict] = []
    seen: set[tuple] = set()

    for r in rows:
        if str(r.get("decision") or "").lower() != "rejected":
            continue

        item_name = str(r.get("item_name") or "").strip()
        parsed = _parse_decision_details(r.get("details"))
        details_l = (parsed["raw"] + " " + item_name).lower()
        item_l = item_name.lower()

        # نوع الرفض ومستوى التطابق
        scope = "item"  # item | alternative | whole_order
        matched_key = None
        rejected_what = item_name or "—"
        rejected_alternative = parsed.get("alternative") or ""

        if item_name == "(كل الطلب)":
            scope = "whole_order"
            matched_key = "(كل الطلب)"
            rejected_what = "الطلب كاملاً (كل الأصناف الناقصة في ذلك الوقت)"
        elif item_l in names:
            matched_key = item_l
            # إذا كان الاسم المسجّل هو بديل تجاري وليس الصنف الأصلي
            info = proposal_map.get(item_l) or {}
            if info.get("matched_as") == "alternative":
                scope = "alternative"
                rejected_what = item_name
                rejected_alternative = item_name
            else:
                scope = "item"
                rejected_what = item_name
                if not rejected_alternative and info.get("current_alternatives"):
                    # لا نفترض؛ نترك فارغ إن ما انحفظ البديل وقت الرفض
                    pass
        else:
            for n in names:
                if n and n in details_l:
                    matched_key = n
                    info = proposal_map.get(n) or {}
                    if info.get("matched_as") == "alternative":
                        scope = "alternative"
                        rejected_what = info.get("matched_alt") or n
                        rejected_alternative = rejected_what
                    else:
                        scope = "item"
                        rejected_what = info.get("original_name") or n
                    break

        if not matched_key:
            continue

        key = (matched_key, str(r.get("ts_utc") or ""), str(r.get("id") or ""))
        if key in seen:
            continue
        seen.add(key)

        info = proposal_map.get(matched_key) if matched_key != "(كل الطلب)" else {}
        current_alts = (info or {}).get("current_alternatives") or []

        found.append({
            "scope": scope,
            "rejected_what": rejected_what,
            "rejected_alternative": rejected_alternative,
            "original_name": (info or {}).get("original_name") or (
                rejected_what if scope == "item" else ""
            ),
            "current_alternatives": current_alts,
            "generic_name": (info or {}).get("generic_name") or "",
            "strength": (info or {}).get("strength") or "",
            "dosage_form": (info or {}).get("dosage_form") or "",
            "approver": r.get("approver") or "—",
            "ts": r.get("ts_utc") or "",
            "reason": parsed.get("reason") or "—",
            "status_at_time": parsed.get("status") or "",
            "details_raw": parsed.get("raw") or "",
            "decision_id": r.get("id"),
        })

    return found


def _rejection_card(p: dict) -> str:
    """بطاقة HTML لرفض سابق واحد (كل النصوص مُهرَّبة)."""
    e = lambda v: html.escape(str(v or "—")).replace("\n", " ")
    scope = p.get("scope")
    badge = {"item": "صنف ناقص", "alternative": "بديل مقترح", "whole_order": "طلب كامل"}.get(scope, scope)
    title = "طلب سابق رُفض كاملاً" if scope == "whole_order" else p.get("rejected_what")
    fields = []
    identity = " ".join(str(p.get(k) or "") for k in ("generic_name", "strength", "dosage_form")).strip()
    if identity:
        fields.append(("المادة / التركيز / الشكل", identity))
    if p.get("rejected_alternative"):
        fields.append(("البديل المرفوض", p["rejected_alternative"]))
    if p.get("current_alternatives"):
        alts = p["current_alternatives"]
        more = f" (+{len(alts) - 3})" if len(alts) > 3 else ""
        fields.append(("المقترح الآن", "، ".join(alts[:3]) + more))
    fields += [("الرافض", p.get("approver")), ("التاريخ (UTC)", str(p.get("ts") or "").replace("T", " ")[:16])]
    grid = "".join(
        f'<div><span class="rej-label">{e(k)}</span><span class="rej-value">{e(v)}</span></div>'
        for k, v in fields
    )
    return (
        f'<div class="rej-card" dir="rtl"><div class="rej-head"><span class="rej-badge">{e(badge)}</span>'
        f'<span class="rej-title">{e(title)}</span></div><div class="rej-grid">{grid}</div>'
        f'<div class="rej-reason"><span class="rej-label">سبب الرفض</span>{e(p.get("reason"))}</div></div>'
    )


def _render_previous_rejection_alerts(values: dict) -> None:
    """تنبيه بطاقات بألوان الواجهة عند وجود رفض سابق."""
    prev = _previous_rejections_for_current_order(values or {})
    if not prev:
        return

    _section("سجل الرفض السابق")
    exact = sum(p["scope"] != "whole_order" for p in prev)
    whole = len(prev) - exact
    parts = []
    if exact:
        parts.append(f"{exact} رفض يخص أصنافاً أو بدائل في هذا الطلب")
    if whole:
        parts.append(f"{whole} رفض لطلبات كاملة سابقة (قد تختلف أصنافها)")
    st.markdown(
        f'<div class="rej-banner" dir="rtl"><b>انتبه قبل اتخاذ القرار</b><span>{" · ".join(parts)}</span></div>',
        unsafe_allow_html=True,
    )
    # الرفض المطابق للأصناف أولاً
    ordered = sorted(prev, key=lambda p: p["scope"] == "whole_order")
    st.markdown("".join(map(_rejection_card, ordered[:3])), unsafe_allow_html=True)
    if len(ordered) > 3:
        with st.expander(f"عرض رفوضات أقدم ({len(ordered[3:15])})"):
            st.markdown("".join(map(_rejection_card, ordered[3:15])), unsafe_allow_html=True)


def render_logs_viewer() -> None:
    _section("عارض السجلات")
    st.caption(
        "المصدر الأساسي: جدول decisions في SQLite (db.get_decisions). "
        "يُعرض أيضاً سجل خطوات الوكيل في الجلسة الحالية عند توفره."
    )

    # فلاتر
    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    with f1:
        q = st.text_input("بحث فوري", placeholder="اسم صنف، موافق، نص القرار...", key="logs_q")
    with f2:
        decision_f = st.selectbox(
            "نوع القرار",
            options=["ALL", "approved", "rejected", "edited"],
            format_func=lambda x: "الكل" if x == "ALL" else DECISION_LABELS.get(x, x),
            key="logs_decision",
        )
    with f3:
        source_f = st.selectbox(
            "المصدر",
            options=["ALL", "decisions", "agent_steps", "ui"],
            format_func=lambda x: {
                "ALL": "الكل",
                "decisions": "قرارات SQLite",
                "agent_steps": "خطوات الوكيل",
                "ui": "واجهة الجلسة",
            }.get(x, x),
            key="logs_source",
        )
    with f4:
        date_f = st.date_input("من تاريخ (UTC)", value=None, key="logs_date")

    b1, b2, b3, b4 = st.columns(4)
    with b1:
        if st.button("تحديث", use_container_width=True, key="logs_refresh"):
            st.rerun()
    with b2:
        export_fmt = st.selectbox(
            "صيغة التصدير",
            ["JSON", "CSV"],
            key="logs_export_fmt",
            label_visibility="collapsed",
        )
    with b3:
        do_export = st.button("تصدير المعروض", use_container_width=True, key="logs_export_btn")
    with b4:
        if st.button("مسح عرض الجلسة", use_container_width=True, key="logs_clear_btn"):
            st.session_state.confirm_clear_logs = True

    if st.session_state.confirm_clear_logs:
        st.warning("تأكيد مسح سجلات العرض المحلية للجلسة فقط؟ (جدول decisions في SQLite لن يُمس)")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("نعم، امسح العرض المحلي", type="primary", key="logs_clear_yes"):
                st.session_state.session_ui_logs = []
                st.session_state.step_log = []
                st.session_state.confirm_clear_logs = False
                st.session_state.logs_page = 0
                st.rerun()
        with c2:
            if st.button("إلغاء", key="logs_clear_no"):
                st.session_state.confirm_clear_logs = False
                st.rerun()

    # دمج المصادر
    all_logs: list[dict] = []
    all_logs.extend(_load_decision_logs(limit=500))
    all_logs.extend(_load_session_step_logs())
    for row in st.session_state.session_ui_logs:
        all_logs.append({
            "id": None,
            "ts": row.get("ts", ""),
            "level": row.get("level", "INFO"),
            "source": row.get("source", "ui"),
            "message": row.get("message", ""),
            "decision": None,
            "item_code": None,
            "item_name": None,
            "approver": None,
            "details": row.get("details"),
            "raw": row,
        })

    # الأحدث أولاً (حسب ts إن وُجد)
    all_logs = sorted(all_logs, key=lambda x: x.get("ts") or "", reverse=True)

    def _match(row: dict) -> bool:
        if decision_f != "ALL" and row.get("decision") != decision_f:
            # سجلات بدون decision (خطوات الوكيل) تُستبعد عند فلتر قرار محدد
            if row.get("source") == "decisions":
                return False
            return False
        if source_f != "ALL" and row.get("source") != source_f:
            return False
        if q:
            blob = " ".join([
                str(row.get("message") or ""),
                str(row.get("item_name") or ""),
                str(row.get("item_code") or ""),
                str(row.get("approver") or ""),
                str(row.get("details") or ""),
            ]).lower()
            if q.lower() not in blob:
                return False
        if date_f and row.get("ts"):
            try:
                ts_s = str(row["ts"]).replace("Z", "+00:00")
                ts_date = datetime.fromisoformat(ts_s).date()
                if ts_date < date_f:
                    return False
            except Exception:
                pass
        return True

    filtered = [r for r in all_logs if _match(r)]

    if do_export and filtered:
        if export_fmt == "JSON":
            payload = json.dumps(
                [r.get("raw") if r.get("raw") is not None else r for r in filtered],
                ensure_ascii=False,
                indent=2,
                default=str,
            )
            st.download_button(
                "تحميل JSON",
                payload,
                file_name=f"pharmaguard_logs_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json",
                mime="application/json",
                key="logs_dl_json",
            )
        else:
            df_exp = pd.DataFrame([
                {
                    "ts": r.get("ts"),
                    "source": r.get("source"),
                    "decision": r.get("decision"),
                    "item_code": r.get("item_code"),
                    "item_name": r.get("item_name"),
                    "approver": r.get("approver"),
                    "message": r.get("message"),
                    "details": r.get("details"),
                }
                for r in filtered
            ])
            csv_bytes = df_exp.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "تحميل CSV",
                csv_bytes,
                file_name=f"pharmaguard_logs_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
                key="logs_dl_csv",
            )

    total = len(filtered)
    if total == 0:
        st.markdown(
            '<div class="empty-state">لا توجد سجلات مطابقة للفلاتر الحالية.</div>',
            unsafe_allow_html=True,
        )
    else:
        pages = max(1, (total + LOGS_PAGE_SIZE - 1) // LOGS_PAGE_SIZE)
        page = min(st.session_state.logs_page, pages - 1)
        st.session_state.logs_page = page
        start = page * LOGS_PAGE_SIZE
        chunk = filtered[start: start + LOGS_PAGE_SIZE]

        st.caption(f"عرض {start + 1}–{min(start + LOGS_PAGE_SIZE, total)} من {total}")

        for i, row in enumerate(chunk):
            level = row.get("level") or "INFO"
            decision = row.get("decision")
            if decision == "approved":
                badge_cls = "log-decision-approved"
            elif decision == "rejected":
                badge_cls = "log-decision-rejected"
            elif decision == "edited":
                badge_cls = "log-decision-edited"
            elif level in ("WARN", "WARNING"):
                badge_cls = "log-level-warn"
            elif level == "ERROR":
                badge_cls = "log-level-error"
            else:
                badge_cls = "log-level-info"

            ts_show = row.get("ts") or "—"
            label = f"{ts_show}  |  {row.get('source', '')}  —  {str(row.get('message', ''))[:90]}"
            with st.expander(label):
                st.markdown(
                    f'<span class="{badge_cls}">{decision or level}</span>',
                    unsafe_allow_html=True,
                )
                st.write("**الرسالة:**", row.get("message"))
                st.write("**المصدر:**", row.get("source"))
                st.write("**الوقت (UTC):**", row.get("ts") or "—")
                if row.get("item_name") or row.get("item_code"):
                    st.write("**الصنف:**", row.get("item_name") or "—", "|", row.get("item_code") or "—")
                if row.get("approver"):
                    st.write("**الموافق/المراجع:**", row.get("approver"))
                if row.get("details") is not None:
                    st.write("**التفاصيل:**")
                    if isinstance(row["details"], (dict, list)):
                        st.json(row["details"])
                    else:
                        st.code(str(row["details"]))
                st.write("**JSON الخام:**")
                st.code(
                    json.dumps(row.get("raw") if row.get("raw") is not None else row,
                               ensure_ascii=False, indent=2, default=str),
                    language="json",
                )

        nav_l, nav_c, nav_r = st.columns([1, 2, 1])
        with nav_l:
            if st.button("السابق", disabled=page <= 0, key="logs_prev"):
                st.session_state.logs_page = max(0, page - 1)
                st.rerun()
        with nav_c:
            st.markdown(
                f"<div style='text-align:center;color:#1549a8;'>صفحة {page + 1} / {pages}</div>",
                unsafe_allow_html=True,
            )
        with nav_r:
            if st.button("التالي", disabled=page >= pages - 1, key="logs_next"):
                st.session_state.logs_page = min(pages - 1, page + 1)
                st.rerun()



# ---------------------------------------------------------------------------
# الشريط الجانبي: الإعدادات
# ---------------------------------------------------------------------------
_, settings_col = st.columns([5, 1])
with settings_col:
    with st.popover("الإعدادات", icon=":material/settings:", use_container_width=True):
        st.markdown("### إعدادات الوكيل")
        goal = st.text_area(
            "الهدف",
            value="اكشف النواقص واقترح بدائل مطابقة",
            height=80,
        )
        threshold = st.number_input(
            "الحد الأدنى لأيام التغطية",
            min_value=1.0,
            value=14.0,
            step=1.0,
        )
        use_samples = st.checkbox(
            "استخدام ملفات العيّنة الاصطناعية (اختبار تجريبي منفصل)",
            value=False,
            help="عند تفعيلها سيحلّل الوكيل ملفات العيّنة بدلاً من الإدخالات اليدوية؛ أطفئيها لاختبار دواء أدخلتيه بنفسك.",
        )

        st.divider()
        st.markdown("### إعدادات Telegram")
        chat_id_input = st.text_input(
            "معرّف المحادثة (Chat ID)",
            value=os.environ.get("TELEGRAM_CHAT_ID", ""),
            help="أدخلي معرّف حسابك لإرسال الإشعارات.",
        )
        with st.expander("كيف أحصل على معرّف المحادثة؟"):
            st.markdown(
                """
1. افتح بوت المشروع واضغط `/start`.
2. افتح `@userinfobot` لمعرفة معرّف حسابك.
3. انسخ الرقم والصقه في الحقل أعلاه.
                """
            )
        bot_username = os.environ.get("TELEGRAM_BOT_USERNAME", "").lstrip("@")
        if bot_username:
            st.link_button("فتح بوت المشروع", f"https://t.me/{bot_username}", use_container_width=True)

# ---------------------------------------------------------------------------
# الترويسة الرئيسية (Hero Header)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero-banner">
        <div>
            <h1 class="hero-title">PharmaGuard-AR</h1>
            <div class="hero-subtitle">الوكيل الذكي لكشف النواقص الدوائية واقتراح البدائل المطابقة ببوابة أدلة وموافقة صيدلاني</div>
            <div class="hero-chips">
                <span>بوابة أدلة</span><span>لا إرسال قبل موافقة الصيدلاني</span><span>تقارير Excel وTelegram</span>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# تحديد حالة شريط المراحل (Stepper)
# ---------------------------------------------------------------------------
values = st.session_state.last_values or {}
result_obj = values.get("result") or {}
is_done = bool(result_obj.get("action") or result_obj.get("excel_path") or result_obj.get("telegram"))

# ---------------------------------------------------------------------------
# شريط التنقّل بين الخطوات
# ---------------------------------------------------------------------------
step_labels = [
    "1. الإدخال والمراجعة",
    "2. تشغيل الوكيل",
    "3. موافقة الصيدلاني" + (" (معلّق)" if st.session_state.paused else ""),
    "4. السجلات",
]
step_done = [bool(values) or st.session_state.paused, st.session_state.paused or is_done, is_done, False]
step_icons = [":material/edit_note:", ":material/play_circle:", ":material/verified_user:", ":material/history:"]
for i, col in enumerate(st.container(key="steps").columns(4)):
    with col:
        if st.button(
            step_labels[i] + (" ✓" if step_done[i] else ""),
            key=f"nav_{i}",
            icon=step_icons[i],
            type="primary" if st.session_state.current_step == i else "secondary",
            use_container_width=True,
        ):
            _go_step(i)

# ===========================================================================
# الخطوة 1: الإدخال اليدوي والمراجعة
# ===========================================================================
if st.session_state.current_step == 0:
    _section("إضافة صنف يدوياً من الصيدلي")
    st.caption("أدخل ما تعرفه فقط. الحقول الفارغة ستبقى «غير متوفرة» ولن تُحوّل إلى صفر.")

    c_qty, c_sales = st.columns(2)
    with c_qty:
        st.checkbox("الكمية غير معروفة", value=True, key="chk_qty_unknown")
    with c_sales:
        st.checkbox("كمية البيع غير معروفة", value=True, key="chk_sales_unknown")

    with st.form("manual_pharmacy_entry", clear_on_submit=True):
        m1, m2, m3 = st.columns(3)
        with m1:
            item_name = st.text_input("اسم الدواء أو العبوة *")
            item_code = st.text_input(
                "رمز الصنف / الباركود (اختياري)",
                placeholder="اكتب الرقم أو امسح الباركود من ماسح USB",
            )
            active_ingredient = st.text_input("المادة الفعالة (إن عُرفت)")
        with m2:
            strength = st.text_input("التركيز (مثال: 500 MG)")
            dosage_form_label = st.selectbox("الشكل الدوائي", options=list(FORM_OPTIONS.keys()), index=0)
            branch = st.text_input("الفرع (اختياري)")
        with m3:
            quantity_value = st.number_input(
                "الكمية المتوفرة", min_value=0.0, value=0.0, step=1.0,
                disabled=st.session_state.chk_qty_unknown,
            )
            sales_value = st.number_input(
                "كمية البيع للفترة", min_value=0.0, value=0.0, step=1.0,
                disabled=st.session_state.chk_sales_unknown,
            )
            inventory_date = st.date_input("تاريخ الجرد")

        confidence = st.radio(
            "مستوى وضوح البيانات",
            options=["confirmed", "estimated", "unknown"],
            format_func=lambda x: CONFIDENCE_LABELS[x],
            horizontal=True,
        )
        submitted = st.form_submit_button("إضافة الإدخال", type="primary")

    if submitted:
        item_name = item_name.strip()
        if not item_name:
            st.error("اسم الدواء إلزامي.")
        else:
            entry = build_manual_entry(
                item_name=item_name,
                item_code=item_code,
                active_ingredient=active_ingredient,
                strength=strength,
                dosage_form=FORM_OPTIONS[dosage_form_label],
                quantity=None if st.session_state.chk_qty_unknown else float(quantity_value),
                sales_quantity=None if st.session_state.chk_sales_unknown else float(sales_value),
                branch=branch,
                inventory_date=inventory_date.isoformat(),
                confidence=confidence,
            )
            # نفرض القيم هنا بعد build_manual_entry أيضاً، حتى لا يعيد
            # أي تطبيع داخل الدالة تحويل الحقول غير المعروفة إلى 0.
            entry["quantity"] = None if st.session_state.chk_qty_unknown else float(quantity_value)
            entry["sales_quantity"] = None if st.session_state.chk_sales_unknown else float(sales_value)

            try:
                import db as dbmod
                db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
                dbmod.init_db(db_path)
                duplicate = dbmod.find_manual_duplicate(
                    item_name=entry["item_name"],
                    item_code=entry["item_code"],
                    branch=entry["branch"],
                    inventory_date=entry["inventory_date"],
                    path=db_path,
                )
                if duplicate:
                    st.session_state.pending_manual_duplicate = {"entry": entry, "duplicate": duplicate}
                else:
                    entry_id = dbmod.log_manual_entry(
                        path=db_path,
                        confidence=confidence,
                        details="manual UI entry",
                        item_name=entry["item_name"],
                        item_code=entry["item_code"],
                        active_ingredient=entry["active_ingredient"],
                        strength=entry["strength"],
                        dosage_form=entry["dosage_form"],
                        quantity=entry["quantity"],
                        sales_quantity=entry["sales_quantity"],
                        branch=entry["branch"],
                        inventory_date=entry["inventory_date"],
                    )
                    entry["db_id"] = entry_id
                    entry["review_status"] = "pending"
                    st.session_state.manual_entries.append(entry)
                    _append_ui_log("INFO", f"إضافة إدخال يدوي: {entry['item_name']}", "ui", {"db_id": entry_id})
                    st.success("تمت إضافة الإدخال بنجاح.")
                st.rerun()
            except Exception as exc:
                st.error(f"تعذر التحقق من الإدخال أو حفظه: {exc}")

    # معالجة التكرار
    pending_duplicate = st.session_state.pending_manual_duplicate
    if pending_duplicate:
        old = pending_duplicate["duplicate"]
        entry = pending_duplicate["entry"]
        st.warning("يوجد إدخال سابق مطابق أو محتمل.")
        st.write({"الإدخال السابق": old, "الإدخال الجديد": entry})
        dup1, dup2 = st.columns(2)
        with dup1:
            if st.button("تحديث السجل السابق بالكمية الجديدة", type="primary"):
                try:
                    import db as dbmod
                    db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
                    dbmod.update_manual_entry(
                        entry_id=old["id"],
                        quantity=entry["quantity"],
                        sales_quantity=entry["sales_quantity"],
                        confidence=entry["data_confidence"],
                        details="updated from manual UI",
                        path=db_path,
                        active_ingredient=entry["active_ingredient"],
                        strength=entry["strength"],
                        dosage_form=entry["dosage_form"],
                    )
                    entry["db_id"] = old["id"]
                    entry["review_status"] = "pending"
                    st.session_state.manual_entries = [
                        e for e in st.session_state.manual_entries if e.get("db_id") != old["id"]
                    ] + [entry]
                    st.session_state.pending_manual_duplicate = None
                    st.success("تم تحديث السجل السابق.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"تعذر تحديث الإدخال: {exc}")
        with dup2:
            if st.button("حفظ كإدخال جديد"):
                try:
                    import db as dbmod
                    db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
                    entry_id = dbmod.log_manual_entry(
                        path=db_path,
                        confidence=entry["data_confidence"],
                        details="manual UI duplicate confirmed",
                        item_name=entry["item_name"],
                        item_code=entry["item_code"],
                        active_ingredient=entry["active_ingredient"],
                        strength=entry["strength"],
                        dosage_form=entry["dosage_form"],
                        quantity=entry["quantity"],
                        sales_quantity=entry["sales_quantity"],
                        branch=entry["branch"],
                        inventory_date=entry["inventory_date"],
                    )
                    entry["db_id"] = entry_id
                    entry["review_status"] = "pending"
                    st.session_state.manual_entries.append(entry)
                    st.session_state.pending_manual_duplicate = None
                    st.success("تم حفظ الإدخال الجديد.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"تعذر حفظ الإدخال الجديد: {exc}")

    if st.session_state.manual_entries:
        _section("الإدخالات المضافة في الجلسة")
        st.dataframe(pd.DataFrame(st.session_state.manual_entries), use_container_width=True, hide_index=True)
        clear_col1, clear_col2 = st.columns(2)
        with clear_col1:
            if st.button("حذف آخر إدخال"):
                removed = st.session_state.manual_entries.pop()
                st.session_state.setdefault("hidden_manual_ids", set()).add(removed.get("db_id"))
                st.rerun()
        with clear_col2:
            if st.button("مسح الإدخالات اليدوية"):
                st.session_state.setdefault("hidden_manual_ids", set()).update(
                    e.get("db_id") for e in st.session_state.manual_entries
                )
                st.session_state.manual_entries = []
                st.rerun()

    # مراجعة الصيدلاني قبل الاعتماد
    _section("مراجعة الإدخالات قبل الاعتماد")
    try:
        import db as dbmod
        db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
        dbmod.init_db(db_path)
        pending = dbmod.get_manual_review_queue(status="pending", path=db_path)
        if pending:
            st.caption("هذه الإدخالات غير مستخدمة في المسار حتى اعتماد صيدلاني.")
            reviewer_name = st.text_input("اسم الصيدلاني المراجع (إلزامي للموافقة)", key="manual_reviewer_name")
            for item in pending:
                with st.expander(f"{item['item_name']} | {item.get('branch') or 'بدون فرع'} | {item.get('confidence')}"):
                    st.write({
                        "رقم الباركود/الصنف": item.get("item_code") or "غير متوفر",
                        "المادة الفعالة": item.get("active_ingredient") or "غير متوفر",
                        "التركيز": item.get("strength") or "غير متوفر",
                        "الشكل": item.get("dosage_form") or "غير متوفر",
                        "الكمية": item.get("quantity") if item.get("quantity") is not None else "غير متوفر",
                        "المبيعات": item.get("sales_quantity") if item.get("sales_quantity") is not None else "غير متوفر",
                        "تاريخ الإدخال": item.get("ts_utc"),
                    })
                    review_note = st.text_input("ملاحظة المراجعة", key=f"review_note_{item['id']}")
                    r1, r2, r3 = st.columns(3)
                    with r1:
                        if st.button("اعتماد الإدخال", key=f"approve_manual_{item['id']}", type="primary"):
                            if not reviewer_name.strip():
                                st.error("اسم المراجع إلزامي للاعتماد.")
                            else:
                                dbmod.review_manual_entry(item["id"], "approved", reviewer_name, review_note, path=db_path)
                                for entry in st.session_state.manual_entries:
                                    if entry.get("db_id") == item["id"]:
                                        entry["review_status"] = "approved"
                                st.success("تم اعتماد الإدخال.")
                                st.rerun()
                    with r2:
                        if st.button("طلب تصحيح", key=f"correction_manual_{item['id']}"):
                            if not reviewer_name.strip():
                                st.error("اسم المراجع إلزامي.")
                            else:
                                dbmod.review_manual_entry(item["id"], "needs_correction", reviewer_name, review_note, path=db_path)
                                st.warning("الإدخال يحتاج تصحيحاً قبل الاعتماد.")
                                st.rerun()
                    with r3:
                        if st.button("رفض الإدخال", key=f"reject_manual_{item['id']}"):
                            if not reviewer_name.strip():
                                st.error("اسم المراجع إلزامي للرفض.")
                            else:
                                dbmod.review_manual_entry(item["id"], "rejected", reviewer_name, review_note, path=db_path)
                                st.error("تم رفض الإدخال.")
                                st.rerun()
        else:
            st.caption("لا توجد إدخالات يدوية بانتظار المراجعة.")
    except Exception as exc:
        st.caption(f"تعذر تحميل قائمة المراجعة: {exc}")

    # زر التنقل للخطوة التالية
    st.markdown("---")
    _, col_next = st.columns([3, 1])
    with col_next:
        if st.button("التالي ← تشغيل الوكيل والنتائج", type="primary", use_container_width=True):
            _go_step(1)

# ===========================================================================
# الخطوة 2: تشغيل الوكيل والنتائج
# ===========================================================================
elif st.session_state.current_step == 1:
    _section("1. مصادر البيانات")
    uploaded_stock = None
    uploaded_sales = None
    uploaded_notes = None

    if use_samples:
        st.warning("وضع العيّنة التجريبية مفعّل: النتائج التالية تخص ملفات العيّنة، ولا تختبر الإدخالات اليدوية المعتمدة. أطفئيه لاختبار أدويتك.")
    else:
        col1, col2, col3 = st.columns(3)
        with col1:
            uploaded_stock = st.file_uploader("مخزون (CSV/Excel)", type=["csv", "xlsx", "xls", "txt"])
        with col2:
            uploaded_sales = st.file_uploader("مبيعات (CSV/Excel)", type=["csv", "xlsx", "xls"])
        with col3:
            uploaded_notes = st.file_uploader("ملاحظات (TXT)", type=["txt"])

    sample_stock = ROOT / "samples" / "pharmacy_stock.xlsx"
    sample_sales = ROOT / "samples" / "pharmacy_sales.csv"
    sample_notes = ROOT / "samples" / "pharmacy_notes.txt"
    if not sample_stock.exists():
        sample_stock = ROOT / "data" / "pharmacy_stock.xlsx"
        sample_sales = ROOT / "data" / "pharmacy_sales.csv"
        sample_notes = ROOT / "data" / "pharmacy_notes.txt"

    run_btn = st.button(
        "تشغيل الوكيل حتى نقطة الموافقة",
        type="primary",
        disabled=st.session_state.paused,
        use_container_width=True,
    )

    if run_btn:
        inventory_paths = []
        sales_path = None
        notes_path = None

        if use_samples:
            if sample_stock.exists():
                inventory_paths = [str(sample_stock)]
            if sample_sales.exists():
                sales_path = str(sample_sales)
            if sample_notes.exists():
                notes_path = str(sample_notes)
            if not inventory_paths:
                st.error("ملفات العيّنة غير موجودة. ارفع ملفاتك يدوياً.")
                st.stop()
        else:
            if uploaded_stock:
                inv = _save_upload(uploaded_stock, Path(uploaded_stock.name).suffix or ".csv")
                if inv:
                    inventory_paths = [inv]
            if uploaded_sales:
                sales_path = _save_upload(uploaded_sales, Path(uploaded_sales.name).suffix or ".csv")
            if uploaded_notes:
                notes_path = _save_upload(uploaded_notes, ".txt")
            approved_manual_entries = [
                e for e in st.session_state.manual_entries
                if e.get("review_status") == "approved"
            ]
            if not inventory_paths and not approved_manual_entries:
                st.error("ارفع ملف مخزون، اعتمد إدخالاً يدوياً، أو فعّل ملفات العيّنة.")
                st.stop()

        with st.spinner("جاري الاستيعاب → التوحيد → التغطية → البدائل → بوابة الأدلة..."):
            graph = build_graph()
            config = {"configurable": {"thread_id": st.session_state.thread_id}}
            initial = {
                "goal": goal,
                "inventory_paths": inventory_paths,
                "sales_path": sales_path or "",
                "notes_path": notes_path or "",
                "chat_id": chat_id_input.strip(),
                "threshold_days": float(threshold),
                "manual_inventory_rows": [
                    {
                        "item_name": e["item_name"],
                        "item_code": e["item_code"],
                        "quantity": e["quantity"],
                        "inventory_date": e["inventory_date"],
                        "active_ingredient": e["active_ingredient"],
                        "strength": e["strength"],
                        "dosage_form": e["dosage_form"],
                        "data_confidence": e["data_confidence"],
                        "branch": e["branch"],
                    }
                    for e in st.session_state.manual_entries
                    if e.get("review_status") == "approved"
                ],
                "manual_sales_rows": [
                    {
                        "code": e["item_code"],
                        "qty_sold": e["sales_quantity"],
                        "date": e["inventory_date"],
                        "branch": e["branch"],
                    }
                    for e in st.session_state.manual_entries
                    if e.get("review_status") == "approved" and e["sales_quantity"] is not None
                ],
            }
            STEP_AR = {
                "plan_node": "0. تقسيم الهدف إلى خطة",
                "ingest_node": "1. قراءة الملفات وتنظيفها",
                "normalize_node": "2. توحيد أسماء الأدوية",
                "coverage_node": "3. حساب أيام التغطية",
                "alternatives_node": "4. البحث عن البدائل",
                "evidence_gate_node": "5. بوابة الأدلة",
            }
            log = []
            try:
                box = st.status("الوكيل يعمل الآن...", expanded=True)
                for chunk in graph.stream(initial, config, stream_mode="updates"):
                    for node, update in chunk.items():
                        if node == "__interrupt__":
                            log.append("6. ⏸ توقف بانتظار موافقة الصيدلاني")
                        else:
                            log.append("" + STEP_AR.get(node, node))
                        box.write(log[-1])
                st.session_state.step_log = log
            except Exception as e:
                st.error(f"خطأ أثناء التشغيل: {e}")
                st.exception(e)
                st.stop()

            state = graph.get_state(config)
            st.session_state.graph = graph
            st.session_state.last_values = state.values
            st.session_state.paused = bool(state.next)
            st.session_state.config = config
            _append_ui_log(
                "INFO",
                "اكتمل تشغيل الوكيل حتى نقطة الموافقة" if st.session_state.paused else "انتهى المسار بدون توقف",
                "ui",
            )

        st.success("اكتمل المسار حتى نقطة الموافقة — اضغط «التالي» للانتقال إلى بوابة الموافقة والتنفيذ." if st.session_state.paused else "انتهى المسار (بدون توقف للموافقة)")
        st.rerun()

    # عرض النتائج
    if values:
        if use_samples:
            st.caption("مصدر النتائج: ملفات العيّنة الاصطناعية.")
        else:
            st.caption("مصدر النتائج: الملفات التي رفعتها والإدخالات اليدوية المعتمدة في هذه الجلسة.")
        clean_n = len(values.get("clean_rows") or [])
        rej_n = len(values.get("rejected_rows") or [])
        real_shortages = [x for x in values.get("shortages") or [] if x.get("below_threshold")]
        alts = values.get("alternatives") or []

        st.markdown(
            f"""
            <div class="kpi-grid">
                <div class="kpi-card ok">
                    <div class="kpi-label">صفوف نظيفة</div>
                    <div class="kpi-value">{clean_n}</div>
                </div>
                <div class="kpi-card info">
                    <div class="kpi-label">صفوف معزولة</div>
                    <div class="kpi-value">{rej_n}</div>
                </div>
                <div class="kpi-card warn">
                    <div class="kpi-label">نواقص فعلية</div>
                    <div class="kpi-value">{len(real_shortages)}</div>
                </div>
                <div class="kpi-card alt">
                    <div class="kpi-label">نتائج البدائل</div>
                    <div class="kpi-value">{len(alts)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        gate = (values.get("result") or {}).get("evidence_gate")
        msg = (values.get("result") or {}).get("message", "")
        if gate:
            st.info(f"**بوابة الأدلة ({gate}):** {msg}")

        # تفاصيل التشغيل والخطة
        col_log, col_plan = st.columns(2)
        with col_log:
            with st.expander("سجل خطوات الوكيل", expanded=False):
                for line in st.session_state.get("step_log", []):
                    st.write(line)
        with col_plan:
            plan = values.get("plan") or {}
            if plan:
                with st.expander("خطة الوكيل المستخرجة من الهدف", expanded=False):
                    for number, step in enumerate(plan.get("steps", []), 1):
                        st.write(f"{number}. {step}")
                    for note in plan.get("notes", []):
                        st.info(note)

        for warning in values.get("ingest_warnings") or []:
            st.warning(warning)

        # جدول النواقص
        shortages = values.get("shortages") or []
        if shortages:
            _section("الأصناف الناقصة / تحتاج مراجعة")
            df_s = pd.DataFrame(shortages)
            df_s = df_s.sort_values(["below_threshold", "coverage_days"], ascending=[False, True])
            show_cols = [c for c in ["original_name", "generic_name", "strength", "dosage_form",
                                      "quantity", "coverage_days", "below_threshold", "match_status", "review_reason"] if c in df_s.columns]
            st.dataframe(df_s[show_cols] if show_cols else df_s, use_container_width=True, hide_index=True)

        # حزم القرار (البدائل + الأدلة)
        if alts:
            _section("حزم القرار (البدائل + الأدلة)")
            low = {x.get("original_name") for x in values.get("shortages") or [] if x.get("below_threshold")}
            alts_sorted = sorted(alts, key=lambda a: (a.get("original_name") not in low, not a.get("candidates")))
            for i, item in enumerate(alts_sorted[:60]):
                status = item.get("status", "")
                name = item.get("original_name", "?")
                cands = item.get("candidates") or []
                with st.expander(f"{i+1}. {name} — {status} | مرشحون: {len(cands)}"):
                    if item.get("message"):
                        st.write(item.get("message"))
                    if cands:
                        for c in cands[:5]:
                            st.markdown(
                                f"""
                                <div class="alt-card">
                                    <strong>{escape(str(c.get('commercial_name')))}</strong> &nbsp;|&nbsp;
                                    {escape(str(c.get('generic_name')))} {escape(str(c.get('strength')))} {escape(str(c.get('dosage_form')))} &nbsp;|&nbsp;
                                    <strong>المخزون:</strong> {escape(str(c.get('stock_status')))} ({escape(str(c.get('stock_quantity')))})
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                            radar = c.get("cascade_shortage_radar") or {}
                            if radar.get("status") == "cascade_risk":
                                st.warning(radar.get("warning"))
                            for e in (c.get("evidence") or [])[:4]:
                                st.caption(f"↳ دليل: {e.get('source')} — {e.get('detail', e.get('note', ''))}")
                    else:
                        st.warning("لا يوجد بديل مطابق أو يحتاج مراجعة صيدلاني.")

        # ملاحظات وصفوف معزولة
        c_n, c_r = st.columns(2)
        with c_n:
            if values.get("notes"):
                with st.expander(f"ملاحظات مستخرجة ({len(values['notes'])})"):
                    st.dataframe([{"السطر": n.get("line_no"), "النص": n.get("text")} for n in values["notes"]], use_container_width=True, hide_index=True)
        with c_r:
            rejected = values.get("rejected_rows") or []
            if rejected:
                with st.expander(f"صفوف معزولة ({len(rejected)})"):
                    st.dataframe(pd.DataFrame(rejected).head(50), use_container_width=True, hide_index=True)

    # أزرار التنقل بين الخطوات
    st.markdown("---")
    col_prev, _, col_next = st.columns([1, 2, 1])
    with col_prev:
        if st.button("→ السابق: الإدخال اليدوي", use_container_width=True):
            _go_step(0)
    with col_next:
        if st.button("التالي ← بوابة الموافقة والتنفيذ", type="primary", use_container_width=True):
            _go_step(2)

# ===========================================================================
# الخطوة 3: بوابة الموافقة والتنفيذ
# ===========================================================================
elif st.session_state.current_step == 2:
    if st.session_state.paused:
        _section("موافقة الصيدلاني (توقف حقيقي Interrupt)")
        st.warning("لن يُرسل أي إشعار أو يُنشأ طلب قبل قرارك الصريح واسم الموافق.")

        col_u1, col_u2 = st.columns(2)
        with col_u1:
            approver = st.text_input("اسم الصيدلاني الموافق (إلزامي للموافقة)", key="approver_name")
        with col_u2:
            chat_id_final = st.text_input(
                "chat_id لإرسال Telegram (إن لم تدخله سابقاً)",
                value=chat_id_input or values.get("chat_id", ""),
                key="chat_id_final",
            )

        order_names = [x.get("original_name") for x in values.get("shortages") or [] if x.get("below_threshold")]
        st.write(f"سيتضمن الطلب **{len(order_names)}** صنفاً ناقصاً.")

        # ميزة: تنبيه الصيدلاني إن وُجد رفض سابق لنفس الأصناف/البدائل
        _render_previous_rejection_alerts(values)

        excluded = st.multiselect(
            "تعديل: استبعد أصنافاً من الطلب",
            options=list(dict.fromkeys(order_names)),
            default=values.get("excluded_items") or [],
        )

        decision = st.radio(
            "القرار النهائي",
            options=["approved", "rejected", "edited"],
            format_func=lambda x: {
                "approved": "موافق",
                "rejected": "رفض",
                "edited": "حفظ التعديل والمراجعة مجدداً",
            }.get(x, x),
            horizontal=True,
        )


        rejection_reason = ""
        if decision == "rejected":
            rejection_reason = st.text_area(
                "سبب الرفض (إلزامي)",
                placeholder="مثال: السعر مرتفع، البديل غير متوفر، أو بيانات الدليل غير كافية",
                key="rejection_reason",
            )

        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("تأكيد القرار ومتابعة", type="primary", use_container_width=True):
                if decision == "approved" and not (approver or "").strip():
                    st.error("الموافقة تتطلب اسم الصيدلاني.")
                elif decision == "rejected" and not (rejection_reason or "").strip():
                    st.error("سبب الرفض إلزامي عند رفض الطلب.")
                else:
                    graph = st.session_state.graph
                    config = st.session_state.config
                    resume = {
                        "decision": decision,
                        "approver": (approver or "").strip(),
                        "chat_id": (chat_id_final or "").strip(),
                        "excluded": excluded,
                        "rejection_reason": (rejection_reason or "").strip(),
                    }
                    with st.spinner("تنفيذ الإجراء (Excel + Telegram + SQLite)..."):
                        try:
                            graph.invoke(Command(resume=resume), config)
                            final_state = graph.get_state(config)
                            st.session_state.last_values = final_state.values
                            st.session_state.paused = bool(final_state.next)
                            _append_ui_log(
                                "INFO",
                                f"تنفيذ قرار: {decision}",
                                "ui",
                                {
                                    "approver": (approver or "").strip(),
                                    "rejection_reason": (rejection_reason or "").strip() or None,
                                },
                            )
                            st.success("تم تنفيذ القرار بنجاح.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"خطأ بعد الموافقة: {e}")
                            st.exception(e)
        with col_b:
            if st.button("إلغاء / إعادة تشغيل", use_container_width=True):
                st.session_state.paused = False
                st.session_state.graph = None
                st.session_state.last_values = {}
                st.rerun()
    elif not is_done:
        st.info("شغّل الوكيل من الخطوة الثانية لتفعيل بوابة الموافقة البشرية.")

    if is_done:
        _section("نتيجة التنفيذ والتقارير")
        excel = result_obj.get("excel_path")
        if excel and Path(excel).exists():
            with open(excel, "rb") as f:
                st.download_button(
                    "تحميل ملف طلب البدائل (Excel)",
                    f,
                    file_name="request_alternatives.xlsx",
                    type="primary",
                    use_container_width=True,
                )
        with st.expander("عرض تفاصيل الاستجابة (JSON)", expanded=True):
            st.json({k: v for k, v in result_obj.items() if k not in ("alternatives",)})

    # زر العودة للخطوة السابقة
    st.markdown("---")
    col_prev, _ = st.columns([1, 3])
    with col_prev:
        if st.button("→ السابق: تشغيل الوكيل والنتائج", use_container_width=True):
            _go_step(1)

# ===========================================================================
# الخطوة 4: عارض السجلات
# ===========================================================================
elif st.session_state.current_step == 3:
    render_logs_viewer()
    st.markdown("---")
    col_prev, _ = st.columns([1, 3])
    with col_prev:
        if st.button("→ السابق: بوابة الموافقة والتنفيذ", use_container_width=True):
            _go_step(2)

# ---------------------------------------------------------------------------
# التذييل (Footer)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="footer-note">
        <strong>PharmaGuard-AR</strong> · فريق Capsoula · لا نصيحة علاجية · لا إرسال قبل موافقة صيدلاني · اللائحة السورية تُفحص على المادة الفعالة فقط.
    </div>
    """,
    unsafe_allow_html=True,
)
