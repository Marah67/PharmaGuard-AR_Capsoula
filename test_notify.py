import json

import pytest
import requests

import notify

TOKEN = "123456789:" + "A" * 35


class FakeResp:
    def __init__(self, payload, code=200):
        self._p, self.status_code = payload, code

    def json(self):
        return self._p


@pytest.fixture()
def box(tmp_path):
    return str(tmp_path / "outbox.jsonl")


def test_no_send_without_approval(monkeypatch, box):
    called = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: called.append(1))
    for approved, who in [(False, "Dr X"), (None, "Dr X"), (True, ""), (True, "   ")]:
        with pytest.raises(notify.NotApproved):
            notify.dispatch_approved_action("123456", "t", approved=approved, approver=who, token=TOKEN, outbox=box)
    assert called == []


def test_sent_ok_with_document(monkeypatch, box, tmp_path):
    sent = []

    def fake_post(url, data=None, files=None, timeout=None):
        sent.append((url.rsplit("/", 1)[1], data["chat_id"]))
        return FakeResp({"ok": True, "result": {"message_id": len(sent)}})

    monkeypatch.setattr(requests, "post", fake_post)
    x = notify.build_request_excel([{"item": "Zefixa", "status": "alternative", "alternative": "Cefimax"}],
                                   str(tmp_path / "r.xlsx"))
    out = notify.dispatch_approved_action("١٢٣٤٥٦٧٨", "t", approved=True, approver="Dr X",
                                          excel_path=x, token=TOKEN, outbox=box)
    assert out["status"] == "sent"
    assert sent == [("sendMessage", "12345678"), ("sendDocument", "12345678")]


def test_network_failure_queues_locally_and_hides_token(monkeypatch, box):
    def boom(url, **k):
        raise requests.ConnectionError(f"failed {url}")

    monkeypatch.setattr(requests, "post", boom)
    out = notify.dispatch_approved_action("123456", "نص", approved=True, approver="Dr X",
                                          token=TOKEN, outbox=box, retries=0)
    assert out["status"] == "queued_local" and TOKEN not in json.dumps(out, ensure_ascii=False)
    rec = json.loads(open(box, encoding="utf-8").read().splitlines()[0])
    assert rec["text"] == "نص" and TOKEN not in json.dumps(rec)


def test_telegram_rejection_and_missing_token_queue(monkeypatch, box):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp({"ok": False, "description": "chat not found"}, 400))
    out = notify.dispatch_approved_action("123456", "t", approved=True, approver="Dr X", token=TOKEN, outbox=box)
    assert out["status"] == "queued_local" and "chat not found" in out["reason"]
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    out = notify.dispatch_approved_action("123456", "t", approved=True, approver="Dr X", outbox=box)
    assert out["status"] == "queued_local" and "TELEGRAM_BOT_TOKEN" in out["reason"]


def test_bad_chat_id_is_input_error(box):
    for bad in ["abc", "", "12", "@user"]:
        with pytest.raises(ValueError):
            notify.dispatch_approved_action(bad, "t", approved=True, approver="Dr X", token=TOKEN, outbox=box)
    assert notify.validate_chat_id("-1001234567890") == "-1001234567890"


def test_message_and_excel(tmp_path):
    rows = [{"item": f"صنف {i}", "coverage_days": 1.5, "status": "no_alternative"} for i in range(400)]
    rows[0]["cascade_warning"] = "تحذير رادار الاستنزاف"
    text = notify.build_message_ar(rows, "Dr X")
    assert len(text) <= 4000 and "Dr X" in text
    assert "تحذير رادار الاستنزاف" in text
    assert "لا تتضمن أي توصية علاجية" in text or "Excel" in text
    path = notify.build_request_excel(rows[:3], str(tmp_path / "o.xlsx"))
    import openpyxl
    ws = openpyxl.load_workbook(path).active
    assert ws.max_row == 4 and ws["A1"].value == "الصنف" and ws.sheet_view.rightToLeft
