# -*- coding: utf-8 -*-
"""decision_ui.py - واجهة القرار (العضو ج)

Streamlit:
  - حقل الهدف + بوابة رفض الجرعات/النصائح
  - عرض حزم القرار
  - أزرار موافق / رفض / تعديل لكل صنف
  - إدخال chat_id للمحكّم
  - بعد الموافقة فقط → Excel + Telegram + SQLite

شغّل: streamlit run decision_ui.py
"""
from __future__ import annotations

import streamlit as st

from decision_pack import build_packs, packs_to_dataframe, summarize
from notify import execute_after_approval, TELEGRAM_TOKEN
from safety_gate import gate as safety_gate

st.set_page_config(page_title="PharmaGuard-AR · قرار الصيدلاني", layout="wide")

st.title("PharmaGuard-AR — حزمة القرار")
st.caption(
    "اقتراح بانتظار موافقة صيدلاني مرخّص، وليس توصية نهائية. "
    "لا إجراء خارجي قبل «موافق»."
)

with st.sidebar:
    st.header("إعدادات الإجراء")
    goal = st.text_area(
        "الهدف",
        value="غطِّ النواقص واقترح بدائل مطابقة",
        help="أي طلب جرعة أو نصيحة علاجية يُرفض فوراً.",
    )
    chat_id = st.text_input(
        "chat_id (Telegram)",
        value=st.session_state.get("chat_id", ""),
        help="المحكّم يدخل chat_id بنفسه. لا تُرسل رسالة بدونها.",
    )
    pharmacist_name = st.text_input("اسم الموافق", value="pharmacist")
    st.session_state["chat_id"] = chat_id

    token_ok = bool(TELEGRAM_TOKEN)
    st.markdown(f"**توكن البوت:** {'✅ موجود' if token_ok else '⚠️ غير موجود (.env / Secrets)'}")
    st.markdown("---")
    st.markdown(
        "بعد الموافقة فقط يتم:\n"
        "1. ملف Excel لطلب البدائل\n"
        "2. رسالة Telegram حقيقية\n"
        "3. تسجيل القرار في SQLite"
    )

# بوابة السلامة قبل أي مسار
sg = safety_gate(goal)
if not sg["allowed"]:
    st.error(sg["note"])
    st.stop()

@st.cache_data(show_spinner="جاري بناء حزم القرار من المخزون والمبيعات...")
def _load_packs():
    packs = build_packs()
    return packs, summarize(packs), packs_to_dataframe(packs)


if "approvals" not in st.session_state:
    st.session_state.approvals = {}

c1, c2 = st.columns([1, 3])
with c1:
    if st.button("🔄 إعادة بناء الحزم", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

packs, summary, df_view = _load_packs()

with c2:
    st.info(
        f"**{summary.get('n_packs', 0)}** حزمة | "
        f"OUT: {summary.get('by_status', {}).get('OUT_OF_STOCK', 0)} · "
        f"LOW: {summary.get('by_status', {}).get('LOW_STOCK', 0)} · "
        f"تحتاج مراجعة: {summary.get('n_needs_review', 0)}"
    )

if not packs:
    st.warning("لا توجد أصناف OUT/LOW حالياً.")
    st.stop()

st.subheader("ملخص الأصناف الناقصة")
st.dataframe(df_view, use_container_width=True, hide_index=True)

st.subheader("قرارات الصيدلاني")
st.caption("الإجراء الخارجي يحدث فقط للأصناف ذات قرار «موافق».")

for p in packs:
    did = p["drug_id"]
    alt = p.get("alternative") or {}
    alt_label = alt.get("type", "—")
    if alt.get("alternative"):
        alt_label = f"{alt['alternative'].get('trade_name')} ({alt.get('type')})"
    elif alt.get("candidates"):
        names = [c.get("trade_name") for c in alt["candidates"][:3]]
        alt_label = f"{', '.join(names)} ({alt.get('type')})"

    with st.expander(
        f"{'🔴' if p['status'] == 'OUT_OF_STOCK' else '🟠'} "
        f"{p['product_name']}  ·  {p['status']}  ·  تغطية: {p.get('coverage_days')} يوم",
        expanded=(p["status"] == "OUT_OF_STOCK"),
    ):
        m1, m2, m3 = st.columns(3)
        m1.metric("الكمية المؤكدة", p.get("confirmed_qty"))
        m2.metric("أيام التغطية", p.get("coverage_days"))
        m3.metric("الثقة", p.get("confidence"))
        st.markdown(f"**البديل المقترح:** {alt_label}")
        st.markdown(f"**السبب:** {alt.get('reason', '—')}")
        st.markdown(
            f"لائحة سورية (مادة): {'نعم' if p.get('in_syria_registry') else 'غير مؤكد / لا'}"
        )
        if p.get("needs_pharmacist_review"):
            st.warning("يحتاج مراجعة صيدلاني قبل الاعتماد")

        options = ["pending", "approve", "reject", "edit"]
        current = st.session_state.approvals.get(did, "pending")
        if current not in options:
            current = "pending"
        choice = st.radio(
            "قرارك",
            options=options,
            format_func=lambda x: {
                "pending": "— لم يُبتّ —",
                "approve": "✅ موافق",
                "reject": "❌ رفض",
                "edit": "✏️ يحتاج تعديل",
            }[x],
            key=f"dec_{did}",
            horizontal=True,
            index=options.index(current),
        )
        st.session_state.approvals[did] = choice

st.markdown("---")
st.subheader("تنفيذ الإجراء (بعد الموافقة فقط)")
n_approve = sum(1 for v in st.session_state.approvals.values() if v == "approve")
n_reject = sum(1 for v in st.session_state.approvals.values() if v == "reject")
st.write(f"موافق: **{n_approve}** · مرفوض: **{n_reject}**")

if st.button(
    "إرسال الطلبات الموافق عليها (Excel + Telegram + SQLite)",
    type="primary",
    disabled=(n_approve == 0),
):
    if not chat_id.strip():
        st.error("أدخل chat_id في الشريط الجانبي قبل الإرسال.")
    else:
        with st.spinner("جاري إنشاء الملف وإرسال الرسالة وتسجيل القرار..."):
            result = execute_after_approval(
                packs,
                st.session_state.approvals,
                chat_id=chat_id.strip(),
                pharmacist_name=pharmacist_name or "pharmacist",
            )
        if result.get("ok"):
            st.success(
                f"تم: {result['n_approved']} صنف · "
                f"Excel: `{result.get('excel_path')}` · "
                f"Telegram message_id={result['telegram'].get('message_id')} · "
                f"مسجّل: {result.get('n_logged')}"
            )
        else:
            st.error(result.get("error") or "فشل الإرسال")
            if result.get("excel_path"):
                st.info(f"ملف Excel محفوظ محلياً (خطة بديلة): `{result['excel_path']}`")
            if result.get("fallback_note"):
                st.warning(result["fallback_note"])

st.caption("PharmaGuard-AR · Capsoula · لا نصيحة علاجية ولا جرعات.")
