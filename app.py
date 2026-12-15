"""
PharmaGuard-AR — واجهة Streamlit الموحدة
مسار: ingest → normalize → coverage → alternatives → evidence gate
      → HUMAN APPROVAL (interrupt حقيقي) → Excel + Telegram + SQLite

قواعد المسابقة:
- لا إرسال قبل «موافق» مع اسم الموافق
- chat_id يدخله المحكّم بنفسه
- التوكن من Secrets / .env فقط
- بيانات اصطناعية فقط
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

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

st.set_page_config(
    page_title="PharmaGuard-AR",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("💊 PharmaGuard-AR")
st.caption("وكيل بدائل الأدوية —   · RoboCraft 2.0.0 · مسار الصيدلة والدواء")

# ---------------------------------------------------------------------------
# Sidebar: إعدادات
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("الإعدادات")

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
        "استخدام ملفات العيّنة الاصطناعية",
        value=True,
    )

    st.markdown("---")

    st.markdown("### إعدادات Telegram")

    chat_id_input = st.text_input(
        "معرّف المحادثة (Chat ID)",
        value=os.environ.get("TELEGRAM_CHAT_ID", ""),
        help="أدخلي معرّف حسابك لإرسال الإشعارات.",
    )

    st.caption("خطوات الحصول على معرّف المحادثة:")

    st.markdown("""
    1. افتحي بوت المشروع واضغطي على `/start`.
    2. افتحي البوت `@userinfobot` لمعرفة معرّف حسابك.
    3. انسخي الرقم والصقيه في الحقل أعلاه.
    """)

    bot_username = os.environ.get(
        "TELEGRAM_BOT_USERNAME", ""
    ).lstrip("@")

    if bot_username:
        st.markdown(
            f"[فتح بوت المشروع](https://t.me/{bot_username})"
        )

    st.markdown("---")

    st.markdown("### نقاط التحقق الأساسية")

    st.markdown("""
    1. **أدوات حقيقية:** النتائج ناتجة عن معالجة فعلية وليست بيانات ثابتة.
    2. **إشعارات Telegram:** إرسال رسائل حقيقية عبر البوت.
    3. **موافقة الصيدلي:** توقف فعلي للوكيل حتى صدور الموافقة.
    4. **تنسيق البيانات:** دعم الأعمدة والتواريخ والأرقام العربية.
    5. **المصدر السوري:** المطابقة تعتمد على المادة الفعالة فقط.
    6. **حماية البيانات:** عدم تضمين المفاتيح السرية داخل الكود.
    """)
# ---------------------------------------------------------------------------
# رفع الملفات أو العينات
# ---------------------------------------------------------------------------
st.subheader("1. الملفات")
col1, col2, col3 = st.columns(3)

uploaded_stock = None
uploaded_sales = None
uploaded_notes = None

if not use_samples:
    with col1:
        uploaded_stock = st.file_uploader("مخزون (CSV/Excel)", type=["csv", "xlsx", "xls", "txt"])
    with col2:
        uploaded_sales = st.file_uploader("مبيعات (CSV/Excel)", type=["csv", "xlsx", "xls"])
    with col3:
        uploaded_notes = st.file_uploader("ملاحظات (TXT)", type=["txt"])

# إدخال يدوي بسيط للصيدلي عند نقص الملفات أو عدم توفر بيانات كاملة
st.subheader("إضافة من الصيدلي")
st.caption("أدخل ما تعرفه فقط. الحقول الفارغة ستبقى «غير متوفرة» ولن تُحوّل إلى صفر.")
if "manual_entries" not in st.session_state:
    st.session_state.manual_entries = []
if "pending_manual_duplicate" not in st.session_state:
    st.session_state.pending_manual_duplicate = None

# --- التعديل هنا: سحب الـ Checkboxes برا الـ Form ---
st.write("**الكميات (تعديل سريع):**")
c_qty, c_sales = st.columns(2)
with c_qty:
    quantity_unknown = st.checkbox("الكمية غير معروفة", value=True, key="chk_qty_unknown")
with c_sales:
    sales_unknown = st.checkbox("كمية البيع غير معروفة", value=True, key="chk_sales_unknown")
# ---------------------------------------------------

from manual_entry import CONFIDENCE_LABELS, FORM_OPTIONS, build_manual_entry, missing_manual_fields

with st.form("manual_pharmacy_entry", clear_on_submit=True):
    m1, m2, m3 = st.columns(3)
    with m1:
        item_name = st.text_input("اسم الدواء أو العبوة *")
        item_code = st.text_input(
            "رمز الصنف / الباركود (اختياري)",
            placeholder="اكتب الرقم أو امسح الباركود من ماسح USB",
            help="يمكنك استخدام ماسح الباركود مثل لوحة مفاتيح؛ الصق أو امسح الرقم هنا.",
        )
        active_ingredient = st.text_input("المادة الفعالة (إن عُرفت)")
    with m2:
        strength = st.text_input("التركيز (مثال: 500 MG)")
        dosage_form_label = st.selectbox(
            "الشكل الدوائي",
            options=list(FORM_OPTIONS.keys()),
            index=0,
        )
        branch = st.text_input("الفرع (اختياري)")
    with m3:
        # --- الحقول بقت بتقرأ من الـ Checkboxes اللي برا ---
        quantity_value = st.number_input(
            "الكمية المتوفرة",
            min_value=0.0,
            value=0.0,
            step=1.0,
            disabled=st.session_state.chk_qty_unknown,
        )
        sales_value = st.number_input(
            "كمية البيع للفترة",
            min_value=0.0,
            value=0.0,
            step=1.0,
            disabled=st.session_state.chk_sales_unknown,
        )
        inventory_date = st.date_input("تاريخ الجرد")

    confidence = st.radio(
        "مستوى وضوح البيانات",
        options=["confirmed", "estimated", "unknown"],
        format_func=lambda x: CONFIDENCE_LABELS[x],
        horizontal=True,
    )
    submitted = st.form_submit_button("إضافة الإدخال")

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
            # --- نقرأ القيمة حسب الـ Checkbox اللي برا ---
            quantity=None if st.session_state.chk_qty_unknown else float(quantity_value),
            sales_quantity=None if st.session_state.chk_sales_unknown else float(sales_value),
            branch=branch,
            inventory_date=inventory_date.isoformat(),
            confidence=confidence,
        )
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
                st.session_state.pending_manual_duplicate = {
                    "entry": entry,
                    "duplicate": duplicate,
                }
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
                st.success("تمت إضافة الإدخال.")
            st.rerun()
        except Exception as exc:
            st.error(f"تعذر التحقق من الإدخال أو حفظه: {exc}")

pending_duplicate = st.session_state.pending_manual_duplicate
if pending_duplicate:
    old = pending_duplicate["duplicate"]
    entry = pending_duplicate["entry"]
    st.warning("يوجد إدخال سابق مطابق أو محتمل.")
    st.write({
        "الإدخال السابق": old,
        "الإدخال الجديد": entry,
    })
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
                st.success("تم تحديث السجل السابق بدلاً من إنشاء تكرار.")
                st.rerun()
            except Exception as exc:
                st.error(f"تعذر تحديث الإدخال: {exc}")
    with dup2:
        if st.button("حفظ كتجديد إدخال جديد"):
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
                st.success("تم حفظ الإدخال الجديد بعد التأكيد.")
                st.rerun()
            except Exception as exc:
                st.error(f"تعذر حفظ الإدخال الجديد: {exc}")

if st.session_state.manual_entries:
    import pandas as pd
    st.caption(f"عدد الإدخالات المضافة: {len(st.session_state.manual_entries)}")
    st.dataframe(pd.DataFrame(st.session_state.manual_entries), use_container_width=True)
    clear_col1, clear_col2 = st.columns(2)
    with clear_col1:
        if st.button("حذف آخر إدخال"):
            st.session_state.manual_entries.pop()
            st.rerun()
    with clear_col2:
        if st.button("مسح الإدخالات اليدوية"):
            st.session_state.manual_entries = []
            st.rerun()

# مراجعة أسبوعية/فورية للإدخالات اليدوية قبل إدخالها لمسار المخزون
st.subheader("مراجعة الإدخالات قبل الاعتماد")
try:
    import db as dbmod
    db_path = os.environ.get("PHARMA_DB", "pharmaguard.db")
    dbmod.init_db(db_path)
    pending = dbmod.get_manual_review_queue(status="pending", path=db_path)
    if pending:
        st.caption("هذه الإدخالات غير مستخدمة في المسار حتى اعتماد صيدلاني.")
        reviewer_name = st.text_input(
            "اسم الصيدلاني المراجع (إلزامي للموافقة)",
            key="manual_reviewer_name",
        )
        for item in pending:
            with st.expander(
                f"{item['item_name']} | {item.get('branch') or 'بدون فرع'} | "
                f"{item.get('confidence')}"
            ):
                st.write({
                    "رقم الباركود/الصنف": item.get("item_code") or "غير متوفر",
                    "المادة الفعالة": item.get("active_ingredient") or "غير متوفر",
                    "التركيز": item.get("strength") or "غير متوفر",
                    "الشكل": item.get("dosage_form") or "غير متوفر",
                    "الكمية": item.get("quantity") if item.get("quantity") is not None else "غير متوفر",
                    "المبيعات": item.get("sales_quantity") if item.get("sales_quantity") is not None else "غير متوفر",
                    "تاريخ الإدخال": item.get("ts_utc"),
                })
                review_note = st.text_input(
                    "ملاحظة المراجعة",
                    key=f"review_note_{item['id']}",
                )
                r1, r2, r3 = st.columns(3)
                with r1:
                    if st.button("اعتماد الإدخال", key=f"approve_manual_{item['id']}", type="primary"):
                        if not reviewer_name.strip():
                            st.error("اسم المراجع إلزامي للاعتماد.")
                        else:
                            dbmod.review_manual_entry(
                                item["id"], "approved", reviewer_name,
                                review_note, path=db_path,
                            )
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
                            dbmod.review_manual_entry(
                                item["id"], "needs_correction", reviewer_name,
                                review_note, path=db_path,
                            )
                            st.warning("الإدخال يحتاج تصحيحاً قبل الاعتماد.")
                            st.rerun()
                with r3:
                    if st.button("رفض الإدخال", key=f"reject_manual_{item['id']}"):
                        if not reviewer_name.strip():
                            st.error("اسم المراجع إلزامي للرفض.")
                        else:
                            dbmod.review_manual_entry(
                                item["id"], "rejected", reviewer_name,
                                review_note, path=db_path,
                            )
                            st.error("تم رفض الإدخال.")
                            st.rerun()
    else:
        st.caption("لا توجد إدخالات يدوية بانتظار المراجعة.")
except Exception as exc:
    st.caption(f"تعذر تحميل قائمة المراجعة: {exc}")

sample_stock = ROOT / "samples" / "pharmacy_stock.xlsx"
sample_sales = ROOT / "samples" / "pharmacy_sales.csv"
sample_notes = ROOT / "samples" / "pharmacy_notes.txt"
if not sample_stock.exists():
    sample_stock = ROOT / "data" / "pharmacy_stock.xlsx"
    sample_sales = ROOT / "data" / "pharmacy_sales.csv"
    sample_notes = ROOT / "data" / "pharmacy_notes.txt"

# ---------------------------------------------------------------------------
# حالة الجلسة للـ interrupt
# ---------------------------------------------------------------------------
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "streamlit-session"
if "graph" not in st.session_state:
    st.session_state.graph = None
if "paused" not in st.session_state:
    st.session_state.paused = False
if "last_values" not in st.session_state:
    st.session_state.last_values = {}

def _save_upload(uploaded, suffix: str) -> str | None:
    if uploaded is None:
        return None
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded.getvalue())
    tmp.close()
    return tmp.name

# ---------------------------------------------------------------------------
# تشغيل المسار حتى نقطة الموافقة
# ---------------------------------------------------------------------------
run_btn = st.button("▶ تشغيل الوكيل حتى نقطة الموافقة", type="primary", disabled=st.session_state.paused)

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
            box = st.status("الوكيل يعمل...", expanded=True)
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

    st.success("اكتمل المسار حتى نقطة الموافقة" if st.session_state.paused else "انتهى المسار (بدون توقف للموافقة)")
    st.rerun()

# ---------------------------------------------------------------------------
# عرض النتائج الحالية
# ---------------------------------------------------------------------------
values = st.session_state.last_values or {}
if values:
    st.subheader("خطوات الوكيل")
    for line in st.session_state.get("step_log", []):
        st.write(line)
    plan = values.get("plan") or {}
    if plan:
        with st.expander("خطة الوكيل المستخرجة من الهدف", expanded=True):
            for number, step in enumerate(plan.get("steps", []), 1):
                st.write(f"{number}. {step}")
            for note in plan.get("notes", []):
                st.info(note)
    for warning in values.get("ingest_warnings") or []:
        st.warning(warning)
    if values.get("notes"):
        with st.expander(f"ملاحظات مستخرجة ({len(values['notes'])})"):
            st.dataframe([{"السطر": n.get("line_no"), "النص": n.get("text")} for n in values["notes"]])
    st.subheader("2. ملخص النتائج")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("صفوف نظيفة", len(values.get("clean_rows") or []))
    c2.metric("صفوف معزولة", len(values.get("rejected_rows") or []))
    real = [x for x in values.get("shortages") or [] if x.get("below_threshold")]
    c3.metric("نواقص فعلية", len(real))
    c4.metric("نتائج بدائل", len(values.get("alternatives") or []))

    gate = (values.get("result") or {}).get("evidence_gate")
    msg = (values.get("result") or {}).get("message", "")
    if gate:
        st.info(f"بوابة الأدلة: **{gate}** — {msg}")

    # نواقص
    shortages = values.get("shortages") or []
    if shortages:
        st.markdown("#### الأصناف الناقصة / تحتاج مراجعة")
        import pandas as pd
        df_s = pd.DataFrame(shortages)
        df_s = df_s.sort_values(["below_threshold", "coverage_days"], ascending=[False, True])
        show_cols = [c for c in ["original_name", "generic_name", "strength", "dosage_form",
                                  "quantity", "coverage_days", "below_threshold", "match_status", "review_reason"] if c in df_s.columns]
        st.dataframe(df_s[show_cols] if show_cols else df_s, use_container_width=True)

    # بدائل
    alts = values.get("alternatives") or []
    if alts:
        st.markdown("#### حزم القرار (بدائل + أدلة)")
        low = {x.get("original_name") for x in values.get("shortages") or [] if x.get("below_threshold")}
        alts = sorted(alts, key=lambda a: (a.get("original_name") not in low, not a.get("candidates")))
        for i, item in enumerate(alts[:60]):
            status = item.get("status", "")
            name = item.get("original_name", "?")
            cands = item.get("candidates") or []
            with st.expander(f"{i+1}. {name} — {status} | مرشحون: {len(cands)}"):
                st.write(item.get("message") or "")
                if cands:
                    for c in cands[:5]:
                        st.markdown(
                            f"- **{c.get('commercial_name')}** | "
                            f"{c.get('generic_name')} {c.get('strength')} {c.get('dosage_form')} | "
                            f"المخزون: {c.get('stock_status')} ({c.get('stock_quantity')})"
                        )
                        for e in (c.get("evidence") or [])[:4]:
                            st.caption(f"  دليل: {e.get('source')} — {e.get('detail', e.get('note', ''))}")
                else:
                    st.warning("لا بديل مطابق أو يحتاج مراجعة صيدلاني")

    # صفوف معزولة
    rejected = values.get("rejected_rows") or []
    if rejected:
        with st.expander(f"صفوف معزولة ({len(rejected)})"):
            import pandas as pd
            st.dataframe(pd.DataFrame(rejected).head(50), use_container_width=True)

# ---------------------------------------------------------------------------
# نقطة الموافقة (interrupt)
# ---------------------------------------------------------------------------
if st.session_state.paused:
    st.subheader("3. ⏸ موافقة الصيدلاني (توقف حقيقي)")
    st.warning(". لن يُرسل أي شيء قبل قرارك الصريح.")

    approver = st.text_input("اسم الصيدلاني الموافق (إلزامي للموافقة)", key="approver_name")
    chat_id_final = st.text_input(
        "chat_id لإرسال Telegram (إن لم تدخله سابقاً)",
        value=chat_id_input or values.get("chat_id", ""),
        key="chat_id_final",
    )
    order_names = [x.get("original_name") for x in values.get("shortages") or [] if x.get("below_threshold")]
    st.write(f"سيتضمن الطلب {len(order_names)} صنفاً ناقصاً.")
    excluded = st.multiselect(
        "تعديل: استبعد أصنافاً من الطلب",
        options=list(dict.fromkeys(order_names)),
        default=values.get("excluded_items") or [],
    )

    decision = st.radio(
        "القرار",
        options=["approved", "rejected", "edited"],
        format_func=lambda x: {"approved": "✅ موافق", "rejected": "❌ رفض", "edited": "✏️ حفظ التعديل والمراجعة مجدداً"}.get(x, x),
        horizontal=True,
    )

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("تأكيد القرار ومتابعة", type="primary"):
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
                        st.success("تم تنفيذ القرار.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"خطأ بعد الموافقة: {e}")
                        st.exception(e)
    with col_b:
        if st.button("إلغاء / إعادة تشغيل"):
            st.session_state.paused = False
            st.session_state.graph = None
            st.session_state.last_values = {}
            st.rerun()

# ---------------------------------------------------------------------------
# نتيجة الإجراء
# ---------------------------------------------------------------------------
result = (st.session_state.last_values or {}).get("result") or {}
if result.get("action") or result.get("excel_path") or result.get("telegram"):
    st.subheader("4. نتيجة الإجراء")
    st.json({k: v for k, v in result.items() if k not in ("alternatives",)})
    excel = result.get("excel_path")
    if excel and Path(excel).exists():
        with open(excel, "rb") as f:
            st.download_button("تحميل ملف طلب البدائل (Excel)", f, file_name="request_alternatives.xlsx")

st.markdown("---")
st.caption(
    "PharmaGuard-AR · Capsoula · لا نصيحة علاجية · لا إرسال قبل موافقة صيدلاني · "
    "اللائحة السورية تُفحص على المادة الفعالة فقط."
)
