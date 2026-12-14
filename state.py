"""state.py - "الذاكرة المشتركة" للوكيل.
كل عقدة (خطوة) في الوكيل تقرأ من هذا القاموس وتكتب فيه.
تنبيه: أسماء الحقول متفق عليها مع الفريق، لا تغيّريها وحدك.
"""
from typing import TypedDict, Optional


class AgentState(TypedDict, total=False):
    goal: str                  # هدف المستخدم (يكتبه في الواجهة)
    plan: dict                 # خطة التنفيذ المستخرجة من الهدف
    excluded_items: list       # أصناف استبعدها الصيدلاني عند التعديل
    inventory_paths: list      # مسارات ملفات المخزون
    sales_path: str            # مسار ملف المبيعات
    notes_path: str            # مسار ملاحظات حرة
    chat_id: str               # Telegram chat id (يدخله المحكّم)
    threshold_days: float      # حد أيام التغطية للنواقص
    manual_inventory_rows: list # إدخالات المخزون التي يدخلها الصيدلاني
    manual_sales_rows: list     # إدخالات المبيعات اليدوية

    clean_rows: list           # صفوف المخزون السليمة بعد التنظيف (S1)
    rejected_rows: list        # الصفوف الناقصة المعزولة (S1)
    sales_rows: list           # صفوف المبيعات
    notes: list                # ملاحظات مستخرجة
    ingest_warnings: list      # تحذيرات القراءة

    normalized: list           # أسماء موحّدة: مادة + تركيز + شكل + ثقة (S2)
    shortages: list            # الأصناف الناقصة وأيام التغطية (S3)
    candidates: list           # بدائل مرشّحة من المخزون (S3)
    alternatives: list         # بدائل نهائية بعد التحقق من اللائحة (S3)
    evidence: list             # المراجع التي تدعم كل اقتراح (بوابة الأدلة)
    approval: Optional[str]    # "approved" أو "rejected" أو "edited" (S4)
    result: dict               # نتيجة الإجراء: Excel + Telegram + سجل القرار
