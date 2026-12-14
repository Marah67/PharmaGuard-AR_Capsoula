# PharmaGuard-AR 💊

وكيل ذكاء اصطناعي يساعد الصيدلاني على كشف أصناف المخزون الناقصة واقتراح **بدائل بنفس المادة الفعالة والتركيز والشكل**، مع أدلة لكل اقتراح.

**لا ينفّذ أي إجراء قبل موافقة صيدلاني بشري حقيقي.** لا يقدّم جرعات ولا نصائح علاجية.

فريق **Capsoula** · مسار الصيدلة والدواء · مسابقة **RoboCraft 2.0.0** (المرحلة الثانية).

---

## المتطلبات
- Python 3.10+
- لا يحتاج Ollama ولا GPU
- التوكن في `.env` أو Streamlit Secrets فقط

## التثبيت والتشغيل

```bash
python -m venv .venv
source .venv/bin/activate          # ويندوز: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # ضع TELEGRAM_BOT_TOKEN
streamlit run app.py
```

تجربة التيرمينال (مع توقف الموافقة):
```bash
python demo_flow.py
```

## الحالة النموذجية (للمحكّم)
1. شغّل التطبيق وفعّل «استخدم ملفات العيّنة الاصطناعية».
2. اضغط «تشغيل الوكيل حتى نقطة الموافقة».
3. راجع النواقص والبدائل والأدلة.
4. افتح بوت المشروع في Telegram واضغط `/start`، واعرف رقم حسابك (chat_id) من البوت `@userinfobot`.
   ثم أدخل **اسمك** و**chat_id** واختر «موافق».
5. يُنشأ ملف Excel وتصل رسالة Telegram حقيقية إلى حسابك، ويُسجَّل القرار في SQLite.

## مدخلات تجريبية جديدة
ألغِ تفعيل ملفات العيّنة وارفع `demo_inputs/new_stock.csv` مع `demo_inputs/new_sales.csv`
(فاصل مختلف، أرقام وتواريخ عربية، صف ناقص، اسم غامض، اسم غير موجود).

## أمثلة على الهدف
- `اكشف النواقص واقترح بدائل مطابقة`
- `الأصناف التي تغطيتها أقل من 3 أيام`
- `اعرض الأصناف التي نفدت فقط`

الوصف التقني: `docs/technical_description.pdf` · قياس الأداء: `python measure.py`

## المسار (LangGraph)
```
plan → ingest → normalize → coverage → alternatives → evidence_gate
       → ⏸ HUMAN APPROVAL (interrupt) → action (Excel + Telegram + SQLite)
```

## النقاط الحرجة المطبّقة
| # | الشرط | التطبيق |
|---|--------|---------|
| 1 | أدوات حقيقية | كل عقدة تقرأ ملفات/قواعد فعلية |
| 2 | إجراء خارج المحادثة | Telegram Bot API حقيقي بعد الموافقة |
| 3 | interrupt فعلي | `langgraph.types.interrupt` في `approval_node` |
| 4 | ملفات متنوعة | أعمدة عربية/إنجليزية، أرقام عربية، تواريخ |
| 5 | اللائحة السورية | تحقق من **المادة الفعالة فقط** (مذكور صراحة) |
| 6 | لا مفاتيح في الكود | `.env` / Secrets + `.gitignore` |
| 7 | داخل فكرة البدائل | لا جرعات ولا نصائح علاجية (`safety` / `is_unsafe_request`) |
| 8 | قابل للنشر | Streamlit Cloud بدون اعتماد إلزامي على Ollama |

## هيكل المشروع
```
app.py              واجهة Streamlit الموحدة
agent.py            رسم LangGraph + interrupt
state.py            حالة مشتركة متفق عليها
ingest.py + ingest_extras.py   قراءة وتنظيف
normalize.py        توحيد الأسماء + ثقة
coverage.py         أيام التغطية والنواقص
alternatives.py     بدائل + لائحة سورية + أدلة
notify.py           Excel + Telegram + حماية الموافقة
db.py               سجل القرارات (SQLite)
demo_flow.py        تجربة تيرمينال
data/               قاعدة مصرية + لائحة سورية + عيّنات
samples/            ملفات اصطناعية جاهزة
tests/              pytest
```

## النشر على Streamlit Cloud
1. ارفع المستودع إلى GitHub (امنح اللجنة صلاحية الاطلاع إن كان خاصاً).
2. share.streamlit.io → New app → `app.py`.
3. Settings → Secrets: الصق `TELEGRAM_BOT_TOKEN = "..."`.
4. جرّب الرابط بملف جديد من جهاز آخر.

## إعداد Telegram محلياً
1. أنشئ البوت عبر `@BotFather` واحصل على التوكن.
2. أرسل `/start` للبوت، ثم افتح `https://api.telegram.org/bot<TOKEN>/getUpdates` لمعرفة رقم `chat.id`.
3. انسخ `.env.example` إلى `.env`، وضع التوكن فقط فيه.
4. لا تضع التوكن أو Chat ID في الكود، ولا ترفع ملف `.env`.
5. افحص الإعداد دون كشف الأسرار: `python notify.py --status`
6. أرسل اختباراً حقيقياً: `python notify.py --selftest رقم_chat_id`

## الأمان
- لا بيانات شخصية ولا اسم صيدلانية في المستودع.
- كل الملفات اصطناعية (انظر `DATA_SOURCES.md` إن وُجد).
- أي طلب جرعة/نصيحة علاجية يُرفض.

## الاختبارات
```bash
python -m pytest -q
python demo_flow.py
python run_acceptance_tests.py
```

## حدود معروفة (بصراحة)
- اللائحة السورية: مادة فعالة فقط (لا تراكيز ولا أشكال).
- المطابقة heuristic (rapidfuzz + قواعد) وليست احتمالاً طبياً.
- بدون بيانات مخزون فعلية قد تظهر حالة "unknown".

## الإدخال اليدوي عند نقص البيانات
- يمكن للصيدلاني إضافة اسم الدواء والكمية والمادة الفعالة والتركيز والشكل والبيع والفرع يدويًا.
- القيم الناقصة لا تُستبدل بأصفار؛ تبقى مصنفة كـ `unknown`.
- الإدخالات تُحفظ مؤقتًا داخل جلسة الواجهة وفي جدول SQLite باسم `manual_entries`.
- الإدخال التقديري أو غير المعروف يُرسل للمراجعة ولا يُعامل كهوية دوائية مؤكدة.

---
Capsoula · PharmaGuard-AR · 2026
