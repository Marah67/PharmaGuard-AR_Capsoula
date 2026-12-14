"""
security_check.py  —  فحص أمان المستودع قبل التسليم (العضو د)

يبحث عن: توكن Telegram، مفاتيح مكتوبة بالكود، ملفات أسرار، بريد/هاتف شخصي، وكلمات ممنوعة
(اسم الصيدلانية/الصيدلية) من ملف denylist.txt المحلي (غير مرفوع للمستودع: أضفه إلى .gitignore).

التشغيل:  python security_check.py [مسار_المستودع]      الخروج 0 = نظيف ، 1 = فيه مشاكل
"""
import re
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules", ".idea", ".vscode"}
BINARY_EXT = {".db", ".sqlite", ".xlsx", ".xls", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".pyc", ".mp4"}
SECRET_FILES = {".env", "secrets.toml"}
ALLOWED_EMAILS = {"ieeerasjadara@gmail.com"}   # بريد اللجنة من الخطة

PATTERNS = {
    "telegram_token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "hardcoded_secret": re.compile(r"(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"][^'\"\s]{12,}['\"]"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "phone": re.compile(r"(?<!\d)(?:\+?9(?:63|62)|09|07)\d{8,9}(?!\d)"),
}


def _git_tracked(root: Path):
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, timeout=10)
        return set(out.stdout.split()) if out.returncode == 0 else None
    except Exception:
        return None


def scan(root="."):
    root = Path(root).resolve()
    findings = []
    deny = []
    deny_file = root / "denylist.txt"
    if deny_file.exists():
        deny = [w.strip().lower() for w in deny_file.read_text(encoding="utf-8").splitlines() if w.strip()]

    gi = root / ".gitignore"
    gi_text = gi.read_text(encoding="utf-8") if gi.exists() else ""
    for needed in (".env", "secrets.toml", "denylist.txt"):
        if needed not in gi_text:
            findings.append((".gitignore", 0, "missing_ignore", f"{needed} غير موجود في .gitignore"))

    tracked = _git_tracked(root)
    for p in root.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        rel = str(p.relative_to(root))
        if p.name in SECRET_FILES:
            ignored = p.name in gi_text or ".env" in gi_text if p.name == ".env" else p.name in gi_text
            tracked_now = tracked is not None and rel in tracked
            if tracked_now or (tracked is None and not ignored):
                findings.append((rel, 0, "secret_file", "ملف أسرار داخل المستودع (يجب ألا يُرفع)"))
        if p.suffix.lower() in BINARY_EXT or p.name == "denylist.txt":
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), start=1):
            for kind, rx in PATTERNS.items():
                for m in rx.finditer(line):
                    if kind == "email" and m.group().lower() in ALLOWED_EMAILS:
                        continue
                    findings.append((rel, n, kind, m.group()[:6] + "…"))
            low = line.lower()
            for w in deny:
                if w in low:
                    findings.append((rel, n, "denylist_word", "كلمة ممنوعة"))
    return findings


def main(argv):
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    root = argv[1] if len(argv) > 1 else "."
    findings = scan(root)
    if not findings:
        print("[OK] لا مشاكل أمنية ظاهرة")
        return 0
    for rel, n, kind, detail in findings:
        print(f"[!] {rel}:{n}  [{kind}]  {detail}")
    print(f"\n{len(findings)} ملاحظة. عالجها قبل التسليم.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
