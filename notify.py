"""
notify.py  —  الإجراء الخارجي الحقيقي: Telegram + ملف Excel (ج + د)

القواعد:
  * لا يُرسل شيء قبل "موافق": dispatch_approved_action ترمي NotApproved إذا لم تُمرَّر الموافقة واسم الموافق.
  * التوكن من متغير البيئة TELEGRAM_BOT_TOKEN أو Streamlit Secrets فقط، لا يُكتب بالكود ولا يظهر بالأخطاء.
  * chat_id يدخله المحكّم بنفسه في الواجهة.
  * عند انقطاع الإنترنت أو تعطل Telegram: يُحفظ الطلب محلياً (outbox/outbox.jsonl) مع رسالة واضحة. الخطة البديلة.

اختبار سريع (يرسل رسالة حقيقية):  python notify.py --selftest <CHAT_ID>
"""
import argparse
import json
import os
import re
import time
from datetime import datetime, timezone

import requests
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv:
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from ingest_extras import to_western_digits

API = "https://api.telegram.org/bot{token}/{method}"
OUTBOX = os.environ.get("PHARMA_OUTBOX", "outbox/outbox.jsonl")
MAX_TEXT = 3800   # حد Telegram 4096


class NotApproved(PermissionError):
    """محاولة إرسال بدون موافقة."""


class TelegramError(RuntimeError):
    pass


class MissingToken(TelegramError):
    pass


def get_token(token=None):
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        try:
            import streamlit as st
            token = st.secrets.get("TELEGRAM_BOT_TOKEN")
        except Exception:
            token = None
    if not token:
        raise MissingToken("TELEGRAM_BOT_TOKEN غير مضبوط (متغير بيئة أو Streamlit Secrets)")
    return token


def telegram_setup_status():
    """Returns secret-safe Telegram configuration status for local setup and UI checks."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token:
        try:
            import streamlit as st
            token = st.secrets.get("TELEGRAM_BOT_TOKEN")
        except Exception:
            token = None
    return {
        "token_configured": bool(token),
        "chat_id_configured": bool(str(chat_id or "").strip()),
    }


def validate_chat_id(value):
    """يقبل أرقاماً (وسالبة للمجموعات) بأرقام عربية أو غربية. يرمي ValueError إذا غير صالح."""
    s = to_western_digits(value).strip()
    if not re.fullmatch(r"-?\d{5,20}", s):
        raise ValueError("chat_id غير صالح: يجب أن يكون رقماً (مثال 123456789)")
    return s


def _mask(text, token):
    text = str(text)
    return text.replace(token, "***") if token else text


def _call(method, token, data=None, files=None, timeout=15, retries=1, backoff=0.5):
    url = API.format(token=token, method=method)
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(url, data=data, files=files, timeout=timeout)
            break
        except requests.RequestException as e:
            last = TelegramError("تعذر الاتصال بـ Telegram: " + _mask(e, token))
            if attempt < retries:
                time.sleep(backoff)
    else:
        raise last from None
    try:
        payload = r.json()
    except ValueError:
        raise TelegramError(f"رد غير مفهوم من Telegram (HTTP {r.status_code})") from None
    if not payload.get("ok"):
        raise TelegramError("Telegram رفض الطلب: " + _mask(payload.get("description", r.status_code), token))
    return payload["result"]


def send_message(chat_id, text, token=None, **kw):
    token = get_token(token)
    res = _call("sendMessage", token, data={"chat_id": validate_chat_id(chat_id), "text": text[:4096]}, **kw)
    return {"message_id": res.get("message_id")}


def send_document(chat_id, file_path, caption="", token=None, **kw):
    token = get_token(token)
    with open(file_path, "rb") as f:
        res = _call("sendDocument", token,
                    data={"chat_id": validate_chat_id(chat_id), "caption": caption[:1000]},
                    files={"document": (os.path.basename(file_path), f)}, **kw)
    return {"message_id": res.get("message_id")}


# ---------------------------------------------------------------- بناء المحتوى
STATUS_AR = {"alternative": "له بديل مطابق", "no_alternative": "لا بديل مطابق",
             "needs_review": "يحتاج مراجعة صيدلاني"}


def build_message_ar(rows, approver):
    """rows: [{item, coverage_days, status, alternative, evidence}]  ← الحقول من حزمة القرار."""
    lines = [f"طلب بدائل أدوية — تمت الموافقة من: {approver}", ""]
    for r in rows:
        days = r.get("coverage_days")
        days_txt = f"{days:.1f} يوم" if isinstance(days, (int, float)) else "—"
        line = f"• {r.get('item', '؟')} — تغطية {days_txt} — {STATUS_AR.get(r.get('status'), r.get('status', '—'))}"
        if r.get("alternative"):
            line += f" ← {r['alternative']}"
        lines.append(line)
    lines += ["", "ملاحظة: هذه قائمة طلب مخزون فقط، ولا تتضمن أي توصية علاجية أو جرعات."]
    text = "\n".join(lines)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rsplit("\n", 1)[0] + "\n… (التفاصيل الكاملة في ملف Excel المرفق)"
    return text


def build_request_excel(rows, path):
    """ملف طلب البدائل (openpyxl). الأعمدة بالعربية، والورقة من اليمين لليسار."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    cols = [("item", "الصنف"), ("coverage_days", "أيام التغطية"), ("status", "الحالة"),
            ("alternative", "البديل المقترح"), ("active_ingredient", "المادة الفعالة"),
            ("strength", "التركيز"), ("form", "الشكل"), ("evidence", "المرجع/الدليل"),
            ("confidence", "درجة الثقة"), ("note", "ملاحظة")]
    wb = Workbook()
    ws = wb.active
    ws.title = "طلب البدائل"
    ws.sheet_view.rightToLeft = True
    ws.append([c[1] for c in cols])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")
    for r in rows:
        row = dict(r)
        row["status"] = STATUS_AR.get(row.get("status"), row.get("status", ""))
        ws.append([row.get(k, "") for k, _ in cols])
    for i, (_, title) in enumerate(cols, start=1):
        ws.column_dimensions[chr(64 + i)].width = max(14, len(title) + 6)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    wb.save(path)
    return path


# ---------------------------------------------------------------- الخطة البديلة
def queue_locally(chat_id, text, excel_path, reason, approver, outbox=None):
    outbox = outbox or OUTBOX
    os.makedirs(os.path.dirname(os.path.abspath(outbox)), exist_ok=True)
    rec = {"ts_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chat_id": str(chat_id),
           "approver": approver, "text": text, "excel_path": excel_path, "reason": reason}
    with open(outbox, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return outbox


def dispatch_approved_action(chat_id, text, approved, approver, excel_path=None, token=None, outbox=None, **kw):
    """
    يُستدعى فقط بعد زر "موافق". يرجع dict فيه status = "sent" أو "queued_local".
      * بدون approved/approver ← NotApproved (لا يُرسل شيء).
      * chat_id غير صالح ← ValueError (خطأ إدخال تُظهره الواجهة).
      * أي فشل شبكة/Telegram/توكن ← حفظ محلي + رسالة user_message واضحة.
    """
    if approved is not True or not str(approver or "").strip():
        raise NotApproved("لا إرسال قبل موافقة صيدلاني مسمّى")
    chat_id = validate_chat_id(chat_id)
    token_for_mask = token or os.environ.get("TELEGRAM_BOT_TOKEN")
    try:
        msg = send_message(chat_id, text, token=token, **kw)
        doc = send_document(chat_id, excel_path, caption="ملف طلب البدائل", token=token, **kw) if excel_path else None
        return {"status": "sent", "message_id": msg["message_id"], "document_id": doc and doc["message_id"],
                "user_message": "تم إرسال الطلب إلى Telegram."}
    except (TelegramError, OSError) as e:
        reason = _mask(e, token_for_mask)
        path = queue_locally(chat_id, text, excel_path, reason, approver, outbox)
        return {"status": "queued_local", "reason": reason, "outbox": path,
                "user_message": f"تعذر الإرسال إلى Telegram ({reason}). تم حفظ الطلب محلياً في {path} ويمكن إعادة إرساله."}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="اختبار Telegram")
    ap.add_argument("--status", action="store_true", help="عرض حالة إعداد التوكن والـ chat_id بدون كشفهما")
    ap.add_argument("--selftest", metavar="CHAT_ID")
    a = ap.parse_args()
    if a.status:
        print(json.dumps(telegram_setup_status(), ensure_ascii=False))
        raise SystemExit(0)
    if not a.selftest:
        ap.print_help()
        raise SystemExit(2)
    out = dispatch_approved_action(a.selftest, "رسالة اختبار من PharmaGuard-AR", approved=True, approver="selftest")
    print(out["user_message"])
