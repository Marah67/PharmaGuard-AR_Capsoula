"""demo_flow.py - تجربة الوكيل كاملاً في التيرمينال ببيانات حقيقية.

التشغيل من جذر المشروع:
    python demo_flow.py

يعرض النواقص والبدائل، ثم يتوقف عند الموافقة ويسألك عن القرار.
بعد الموافقة: Excel + محاولة Telegram + تسجيل في SQLite.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from langgraph.types import Command

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from agent import build_graph


def main():
    app = build_graph()
    config = {"configurable": {"thread_id": "demo-flow"}}

    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    print("=== تشغيل PharmaGuard-AR ===")
    print("الهدف: اكشف النواقص واقترح بدائل مطابقة")
    if chat_id:
        print(f"Telegram chat_id: {chat_id}")
    else:
        print("لا يوجد TELEGRAM_CHAT_ID — بعد الموافقة سيُحفظ الطلب محلياً في outbox/")

    app.invoke(
        {
            "goal": "اكشف النواقص واقترح بدائل مطابقة",
        },
        config,
    )

    state = app.get_state(config)
    values = state.values

    clean_n = len(values.get("clean_rows") or [])
    rejected_n = len(values.get("rejected_rows") or [])
    short_n = len(values.get("shortages") or [])
    alt_n = len(values.get("alternatives") or [])

    print(f"\n--- ملخص ---")
    print(f"صفوف نظيفة: {clean_n} | معزولة: {rejected_n}")
    print(f"نواقص/مراجعة: {short_n} | نتائج بدائل: {alt_n}")
    print("بوابة الأدلة:", values.get("result", {}).get("evidence_gate"))
    print("رسالة البوابة:", values.get("result", {}).get("message"))

    print("\n===== عيّنة من البدائل =====")
    for item in (values.get("alternatives") or [])[:12]:
        cands = item.get("candidates") or []
        first = cands[0]["commercial_name"] if cands else "-"
        print(
            f"- {item.get('original_name')}: {item.get('status')} "
            f"| مرشحون: {len(cands)} | أولهم: {first}"
        )

    if not state.next:
        print("\nانتهى الوكيل دون توقف عند الموافقة.")
        print(values.get("result", {}).get("message"))
        return

    print("\n>>> الوكيل متوقف الآن بانتظار الصيدلاني:", state.next)
    decision = input("القرار (approved / rejected / edited) [approved]: ").strip() or "approved"
    approver = input("اسم الصيدلاني [صيدلاني تجريبي]: ").strip() or "صيدلاني تجريبي"
    if not chat_id:
        chat_id = input("chat_id (اتركه فارغاً للحفظ المحلي): ").strip()

    resume = {"decision": decision, "approver": approver}
    if chat_id:
        resume["chat_id"] = chat_id

    app.invoke(Command(resume=resume), config)

    final = app.get_state(config).values
    result = final.get("result") or {}
    print("\n===== النتيجة النهائية =====")
    print("قرار مسجّل:", final.get("approval"))
    print("الإجراء:", result.get("action"))
    print("Excel:", result.get("excel_path"))
    if result.get("telegram"):
        print("Telegram:", result["telegram"].get("user_message") or result["telegram"])
    if result.get("db_logged"):
        print("SQLite: تم تسجيل القرار")
    if result.get("excel_error"):
        print("خطأ Excel:", result["excel_error"])
    if result.get("telegram_error"):
        print("خطأ Telegram:", result["telegram_error"])
    if result.get("db_error"):
        print("خطأ DB:", result["db_error"])


if __name__ == "__main__":
    main()
