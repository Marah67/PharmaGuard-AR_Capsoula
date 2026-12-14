import security_check


def test_clean_repo_passes(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\nsecrets.toml\ndenylist.txt\n")
    (tmp_path / "a.py").write_text("print('hi')\n")
    assert security_check.scan(tmp_path) == []


def test_detects_token_secret_file_email_phone_and_denylist(tmp_path):
    (tmp_path / ".gitignore").write_text("*.db\n")
    token = "123456789:" + "B" * 35
    mail = "someone" + "@" + "example.com"
    tel = "09" + "91234567"
    (tmp_path / "bad.py").write_text(f'T = "{token}"\nmail = "{mail}"\ntel = "{tel}"\n')
    (tmp_path / ".env").write_text("TELEGRAM_BOT_TOKEN=x\n")
    (tmp_path / "denylist.txt").write_text("pharmacy-real-name\n")
    (tmp_path / "doc.md").write_text("Visit Pharmacy-Real-Name today\n")
    kinds = {f[2] for f in security_check.scan(tmp_path)}
    assert {"telegram_token", "email", "phone", "secret_file", "denylist_word", "missing_ignore"} <= kinds


def test_committee_email_allowed(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\nsecrets.toml\ndenylist.txt\n")
    (tmp_path / "r.md").write_text("ieeerasjadara@gmail.com\n")
    assert security_check.scan(tmp_path) == []
