from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, date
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
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# التصميم المخصص (CSS) + دعم RTL الكامل + خط Cairo
# لوحة ألوان: أزرق أساسي + أوف-وايت + سليت داكن (بدون أخضر/بنفسجي/لافندر)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Cairo', sans-serif !important;
        direction: rtl;
        text-align: right;
    }

    .stApp {
        background-color: #f4f7fb;
    }

    /* ترويسة المشروع (Hero Banner) */
    .hero-banner {
        background: linear-gradient(135deg, #0b2545 0%, #134074 55%, #1d5b9b 100%);
        padding: 1.8rem 2.2rem;
        border-radius: 16px;
        color: #ffffff;
        margin-bottom: 1.4rem;
        box-shadow: 0 10px 25px rgba(11, 37, 69, 0.14);
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 1rem;
    }
    .hero-title {
        font-size: 2rem;
        font-weight: 800;
        margin: 0;
        letter-spacing: -0.3px;
    }
    .hero-subtitle {
        font-size: 0.98rem;
        opacity: 0.92;
        margin-top: 0.35rem;
    }
    .hero-badge {
        background: rgba(255, 255, 255, 0.12);
        border: 1px solid rgba(255, 255, 255, 0.22);
        padding: 0.45rem 1rem;
        border-radius: 999px;
        font-size: 0.85rem;
        font-weight: 600;
    }

    /* شريط المراحل (Stepper) — بدون أخضر */
    .stepper {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.75rem;
        margin-bottom: 1.5rem;
    }
    .step-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 0.7rem 0.9rem;
        text-align: center;
        font-size: 0.88rem;
        font-weight: 600;
        color: #64748b;
        transition: all 0.2s ease;
    }
    .step-card.active {
        background: #eff6ff;
        border-color: #1d5b9b;
        color: #0b2545;
        box-shadow: 0 4px 12px rgba(29, 91, 155, 0.12);
    }
    .step-card.done {
        background: #e8f1fb;
        border-color: #134074;
        color: #0b2545;
    }
    .step-card.paused {
        background: #fffbeb;
        border-color: #f59e0b;
        color: #92400e;
        box-shadow: 0 4px 12px rgba(245, 158, 11, 0.12);
    }

    /* بطاقات المؤشرات (KPI Cards) */
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 1rem;
        margin: 1rem 0 1.4rem 0;
    }
    .kpi-card {
        background: #ffffff;
        border-radius: 14px;
        padding: 1.1rem 1.2rem;
        border: 1px solid #e2e8f0;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        border-right: 5px solid #134074;
    }
    .kpi-card.warn { border-right-color: #dc2626; }
    .kpi-card.ok   { border-right-color: #1d5b9b; }
    .kpi-card.info { border-right-color: #0284c7; }
    .kpi-label {
        font-size: 0.85rem;
        color: #64748b;
        font-weight: 600;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.85rem;
        font-weight: 800;
        color: #0f172a;
        line-height: 1.2;
    }

    /* بطاقة المحتوى */
    .section-box {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 14px;
        padding: 1.2rem 1.4rem;
        margin-bottom: 1.1rem;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
    }
    .section-title {
        font-size: 1.1rem;
        font-weight: 700;
        color: #0b2545;
        margin-bottom: 0.6rem;
    }

    /* بطاقة البديل الدوائي */
    .alt-card {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-right: 4px solid #134074;
        border-radius: 10px;
        padding: 0.85rem 1rem;
        margin-bottom: 0.65rem;
    }

    /* تحسين الأزرار */
    div.stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #0b2545, #1d5b9b);
        border: none;
        border-radius: 10px;
        padding: 0.55rem 1.2rem;
        font-weight: 700;
        color: #ffffff;
        box-shadow: 0 4px 12px rgba(11, 37, 69, 0.2);
    }
    div.stButton > button[kind="primary"]:hover {
        background: linear-gradient(135deg, #134074, #2563eb);
        border: none;
    }

    /* تحسين التبويبات */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.5rem;
        background: #e9eff7;
        padding: 0.35rem;
        border-radius: 12px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 9px;
        padding: 0.45rem 1.1rem;
        font-weight: 700;
        color: #334155;
    }
    .stTabs [aria-selected="true"] {
        background: #ffffff !important;
        color: #0b2545 !important;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
    }

    section[data-testid="stSidebar"] {
        background-color: #ffffff;
        border-left: 1px solid #e2e8f0;
    }

    .footer-note {
        text-align: center;
        color: #64748b;
        font-size: 0.82rem;
        padding: 1rem 0 0.5rem 0;
        border-top: 1px solid #e2e8f0;
        margin-top: 2rem;
    }

    .empty-state {
        text-align: center;
        padding: 2rem 1rem;
        color: #64748b;
        background: #f8fafc;
        border: 1px dashed #cbd5e1;
        border-radius: 12px;
    }
    .log-level-info  { color: #0284c7; font-weight: 700; }
    .log-level-warn  { color: #d97706; font-weight: 700; }
    .log-level-error { color: #dc2626; font-weight: 700; }
    .log-level-debug { color: #64748b; font-weight: 600; }
    .log-decision-approved { color: #1d5b9b; font-weight: 700; }
    .log-decision-rejected { color: #dc2626; font-weight: 700; }
    .log-decision-edited   { color: #d97706; font-weight: 700; }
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


def render_logs_viewer() -> None:
    st.markdown(
        '<div class="section-box"><div class="section-title">📜 عارض السجلات</div>',
        unsafe_allow_html=True,
    )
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
        if st.button("🔄 تحديث", use_container_width=True, key="logs_refresh"):
            st.rerun()
    with b2:
        export_fmt = st.selectbox(
            "صيغة التصدير",
            ["JSON", "CSV"],
            key="logs_export_fmt",
            label_visibility="collapsed",
        )
    with b3:
        do_export = st.button("⬇️ تصدير المعروض", use_container_width=True, key="logs_export_btn")
    with b4:
        if st.button("🗑 مسح عرض الجلسة", use_container_width=True, key="logs_clear_btn"):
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
                f"<div style='text-align:center;color:#64748b;'>صفحة {page + 1} / {pages}</div>",
                unsafe_allow_html=True,
            )
        with nav_r:
            if st.button("التالي", disabled=page >= pages - 1, key="logs_next"):
                st.session_state.logs_page = min(pages - 1, page + 1)
                st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# الشريط الجانبي: الإعدادات
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### ⚙️ إعدادات الوكيل")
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

    st.markdown("---")
    st.markdown("### 📨 إعدادات Telegram")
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
        st.link_button("🚀 فتح بوت المشروع", f"https://t.me/{bot_username}", use_container_width=True)

# ---------------------------------------------------------------------------
# الترويسة الرئيسية (Hero Header)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero-banner">
        <div>
            <h1 class="hero-title">💊 PharmaGuard-AR</h1>
            <div class="hero-subtitle">الوكيل الذكي لكشف النواقص الدوائية واقتراح البدائل المطابقة ببوابة أدلة وموافقة صيدلاني</div>
        </div>
        <div class="hero-badge">🏆 RoboCraft 2.0.0 · فريق Capsoula</div>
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

s1_cls = "done" if values or st.session_state.paused else "active"
s2_cls = "done" if (st.session_state.paused or is_done) else ("active" if values else "")
s3_cls = "done" if is_done else ("paused" if st.session_state.paused else "")
s4_cls = "done" if is_done else ""

st.markdown(
    f"""
    <div class="stepper">
        <div class="step-card {s1_cls}">1. تجهيز البيانات</div>
        <div class="step-card {s2_cls}">2. تحليل الوكيل وبوابة الأدلة</div>
        <div class="step-card {s3_cls}">3. ⏸ موافقة الصيدلاني</div>
        <div class="step-card {s4_cls}">4. Excel · Telegram · SQLite</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# شريط التنقّل بين الخطوات
# ---------------------------------------------------------------------------
nav1, nav2, nav3, nav4 = st.columns(4)
with nav1:
    if st.button(
        "📝 1. الإدخال اليدوي والمراجعة",
        type="primary" if st.session_state.current_step == 0 else "secondary",
        use_container_width=True,
    ):
        _go_step(0)
with nav2:
    if st.button(
        "🚀 2. تشغيل الوكيل والنتائج",
        type="primary" if st.session_state.current_step == 1 else "secondary",
        use_container_width=True,
    ):
        _go_step(1)
with nav3:
    approval_label = "⏸ 3. بوابة الموافقة والتنفيذ" + (" (معلّق)" if st.session_state.paused else "")
    if st.button(
        approval_label,
        type="primary" if st.session_state.current_step == 2 else "secondary",
        use_container_width=True,
    ):
        _go_step(2)
with nav4:
    if st.button(
        "📜 4. السجلات",
        type="primary" if st.session_state.current_step == 3 else "secondary",
        use_container_width=True,
    ):
        _go_step(3)

# ===========================================================================
# الخطوة 1: الإدخال اليدوي والمراجعة
# ===========================================================================
if st.session_state.current_step == 0:
    st.markdown('<div class="section-box"><div class="section-title">➕ إضافة صنف يدوياً من الصيدلي</div>', unsafe_allow_html=True)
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
    st.markdown("</div>", unsafe_allow_html=True)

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
        st.warning("⚠️ يوجد إدخال سابق مطابق أو محتمل.")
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
                    )
                    if entry not in st.session_state.manual_entries:
                        entry["db_id"] = old["id"]
                        entry["review_status"] = "pending"
                        st.session_state.manual_entries.append(entry)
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
        st.markdown('<div class="section-box"><div class="section-title">📋 الإدخالات المضافة في الجلسة</div>', unsafe_allow_html=True)
        st.dataframe(pd.DataFrame(st.session_state.manual_entries), use_container_width=True, hide_index=True)
        clear_col1, clear_col2 = st.columns(2)
        with clear_col1:
            if st.button("حذف آخر إدخال"):
                st.session_state.manual_entries.pop()
                st.rerun()
        with clear_col2:
            if st.button("مسح الإدخالات اليدوية"):
                st.session_state.manual_entries = []
                st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    # مراجعة الصيدلاني قبل الاعتماد
    st.markdown('<div class="section-box"><div class="section-title">🔍 مراجعة الإدخالات قبل الاعتماد</div>', unsafe_allow_html=True)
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
                        if st.button("✅ اعتماد الإدخال", key=f"approve_manual_{item['id']}", type="primary"):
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
                        if st.button("✏️ طلب تصحيح", key=f"correction_manual_{item['id']}"):
                            if not reviewer_name.strip():
                                st.error("اسم المراجع إلزامي.")
                            else:
                                dbmod.review_manual_entry(item["id"], "needs_correction", reviewer_name, review_note, path=db_path)
                                st.warning("الإدخال يحتاج تصحيحاً قبل الاعتماد.")
                                st.rerun()
                    with r3:
                        if st.button("❌ رفض الإدخال", key=f"reject_manual_{item['id']}"):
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
    st.markdown("</div>", unsafe_allow_html=True)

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
    st.markdown('<div class="section-box"><div class="section-title">📂 1. مصادر البيانات</div>', unsafe_allow_html=True)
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
        "▶ تشغيل الوكيل حتى نقطة الموافقة",
        type="primary",
        disabled=st.session_state.paused,
        use_container_width=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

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
                            log.append("✅ " + STEP_AR.get(node, node))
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
                <div class="kpi-card">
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
            st.info(f"🛡️ **بوابة الأدلة ({gate}):** {msg}")

        # تفاصيل التشغيل والخطة
        col_log, col_plan = st.columns(2)
        with col_log:
            with st.expander("📋 سجل خطوات الوكيل", expanded=False):
                for line in st.session_state.get("step_log", []):
                    st.write(line)
        with col_plan:
            plan = values.get("plan") or {}
            if plan:
                with st.expander("🧠 خطة الوكيل المستخرجة من الهدف", expanded=False):
                    for number, step in enumerate(plan.get("steps", []), 1):
                        st.write(f"{number}. {step}")
                    for note in plan.get("notes", []):
                        st.info(note)

        for warning in values.get("ingest_warnings") or []:
            st.warning(warning)

        # جدول النواقص
        shortages = values.get("shortages") or []
        if shortages:
            st.markdown('<div class="section-box"><div class="section-title">⚠️ الأصناف الناقصة / تحتاج مراجعة</div>', unsafe_allow_html=True)
            df_s = pd.DataFrame(shortages)
            df_s = df_s.sort_values(["below_threshold", "coverage_days"], ascending=[False, True])
            show_cols = [c for c in ["original_name", "generic_name", "strength", "dosage_form",
                                      "quantity", "coverage_days", "below_threshold", "match_status", "review_reason"] if c in df_s.columns]
            st.dataframe(df_s[show_cols] if show_cols else df_s, use_container_width=True, hide_index=True)
            st.markdown("</div>", unsafe_allow_html=True)

        # حزم القرار (البدائل + الأدلة)
        if alts:
            st.markdown('<div class="section-box"><div class="section-title">💊 حزم القرار (البدائل + الأدلة)</div>', unsafe_allow_html=True)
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
                                    <strong>{c.get('commercial_name')}</strong> &nbsp;|&nbsp;
                                    {c.get('generic_name')} {c.get('strength')} {c.get('dosage_form')} &nbsp;|&nbsp;
                                    <strong>المخزون:</strong> {c.get('stock_status')} ({c.get('stock_quantity')})
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                            for e in (c.get("evidence") or [])[:4]:
                                st.caption(f"↳ دليل: {e.get('source')} — {e.get('detail', e.get('note', ''))}")
                    else:
                        st.warning("لا يوجد بديل مطابق أو يحتاج مراجعة صيدلاني.")
            st.markdown("</div>", unsafe_allow_html=True)

        # ملاحظات وصفوف معزولة
        c_n, c_r = st.columns(2)
        with c_n:
            if values.get("notes"):
                with st.expander(f"📝 ملاحظات مستخرجة ({len(values['notes'])})"):
                    st.dataframe([{"السطر": n.get("line_no"), "النص": n.get("text")} for n in values["notes"]], use_container_width=True, hide_index=True)
        with c_r:
            rejected = values.get("rejected_rows") or []
            if rejected:
                with st.expander(f"🚫 صفوف معزولة ({len(rejected)})"):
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
        st.markdown('<div class="section-box"><div class="section-title">⏸ موافقة الصيدلاني (توقف حقيقي Interrupt)</div>', unsafe_allow_html=True)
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
        excluded = st.multiselect(
            "تعديل: استبعد أصنافاً من الطلب",
            options=list(dict.fromkeys(order_names)),
            default=values.get("excluded_items") or [],
        )

        decision = st.radio(
            "القرار النهائي",
            options=["approved", "rejected", "edited"],
            format_func=lambda x: {
                "approved": "✅ موافق",
                "rejected": "❌ رفض",
                "edited": "✏️ حفظ التعديل والمراجعة مجدداً",
            }.get(x, x),
            horizontal=True,
        )

        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("تأكيد القرار ومتابعة", type="primary", use_container_width=True):
                if decision == "approved" and not (approver or "").strip():
                    st.error("الموافقة تتطلب اسم الصيدلاني.")
                else:
                    graph = st.session_state.graph
                    config = st.session_state.config
                    resume = {
                        "decision": decision,
                        "approver": (approver or "").strip(),
                        "chat_id": (chat_id_final or "").strip(),
                        "excluded": excluded,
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
                                {"approver": (approver or "").strip()},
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
        st.markdown("</div>", unsafe_allow_html=True)
    elif not is_done:
        st.info("شغّل الوكيل من الخطوة الثانية لتفعيل بوابة الموافقة البشرية.")

    if is_done:
        st.markdown('<div class="section-box"><div class="section-title">📊 نتيجة التنفيذ والتقارير</div>', unsafe_allow_html=True)
        excel = result_obj.get("excel_path")
        if excel and Path(excel).exists():
            with open(excel, "rb") as f:
                st.download_button(
                    "📥 تحميل ملف طلب البدائل (Excel)",
                    f,
                    file_name="request_alternatives.xlsx",
                    type="primary",
                    use_container_width=True,
                )
        with st.expander("عرض تفاصيل الاستجابة (JSON)", expanded=True):
            st.json({k: v for k, v in result_obj.items() if k not in ("alternatives",)})
        st.markdown("</div>", unsafe_allow_html=True)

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
