"""The approval queue and its page."""
import os

import pytest
from fastapi.testclient import TestClient

from investigator import app as page
from investigator.queue import Queue, Refused

ALERT = {"metric": "views_per_session", "value": 2.1, "baseline": 1.5, "change": 0.4, "threshold": 0.1}


def record(summary="A few visitors made thousands of views."):
    memo = {"cause": "bot_traffic", "confidence": "high", "summary": summary, "cannot_tell": "What client it was.",
            "next_step": "Filter them.", "evidence": [{"claim": "Heavy visitors.", "sql": "SELECT 5", "value": 5},
                                                      {"claim": "Their share.", "sql": "SELECT 0.3", "value": 0.3}]}
    return {"memo": memo, "alert": ALERT, "week": "2015-06-29", "model": "m", "queries": 4, "turns": 5, "usd": 0.01, "status": "memo"}


def checked(ok=True):
    return {"numbers_ok": ok, "checks": [{"number": 1, "ok": True, "found": 5, "note": ""},
                                         {"number": 2, "ok": ok, "found": 0.3 if ok else 0.1, "note": "" if ok else "the memo says 0.3, the rerun gives 0.1"}]}


def test_approval_writes_to_the_outbox_once(tmp_path):
    queue = Queue(str(tmp_path))
    number = queue.add(record(), checked())
    assert queue.has("2015-06-29", "views_per_session") and not queue.has("2015-06-29", "orders")
    assert [i["status"] for i in queue.items()] == ["pending"] and os.listdir(queue.outbox) == []
    with pytest.raises(Refused, match="name"):
        queue.decide(number, "approve", "  ")
    with pytest.raises(Refused, match="approve or reject"):
        queue.decide(number, "send", "Ada")
    sent = queue.decide(number, "approve", "Ada", "looks right")
    text = open(sent).read()
    assert "bot_traffic" in text and "Approved by Ada" in text and "looks right" in text and "(checked)" in text
    assert queue.get(number)["status"] == "approved" and queue.get(number)["decided_by"] == "Ada"
    with pytest.raises(Refused, match="already approved"):
        queue.decide(number, "reject", "Bo")
    assert len(os.listdir(queue.outbox)) == 1


def test_a_memo_with_an_unconfirmed_number_cannot_be_approved(tmp_path):
    queue = Queue(str(tmp_path))
    number = queue.add(record(), checked(ok=False))
    with pytest.raises(Refused, match="cannot be approved"):
        queue.decide(number, "approve", "Ada")
    assert queue.decide(number, "reject", "Ada", "wrong share") is None
    assert queue.get(number)["status"] == "rejected" and os.listdir(queue.outbox) == []
    with pytest.raises(Refused):
        queue.add({"memo": None}, None)


def test_page_shows_escapes_and_decides(tmp_path):
    queue = Queue(str(tmp_path))
    good = queue.add(record("<script>alert(1)</script> & more"), checked())
    bad = queue.add(record(), checked(ok=False))
    client = TestClient(page.create_app(str(tmp_path)), follow_redirects=False)

    listing = client.get("/").text
    assert "views_per_session" in listing and "not confirmed" in listing and f"/memo/{good}" in listing

    shown = client.get(f"/memo/{good}").text
    assert "<script>alert(1)</script>" not in shown and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in shown
    assert "Approve and send" in shown and "SELECT 5" in shown and "confirmed, the rerun gives 5" in shown

    blocked = client.get(f"/memo/{bad}").text
    assert "Approve and send" not in blocked and "cannot be approved" in blocked and "the rerun gives 0.1" in blocked
    # the rule holds on the server too, not only in the page
    answer = client.post(f"/memo/{bad}/decide", content="decision=approve&who=Ada")
    assert answer.status_code == 303 and "problem=" in answer.headers["location"]
    assert "cannot be approved" in client.get(answer.headers["location"]).text and queue.get(bad)["status"] == "pending"

    answer = client.post(f"/memo/{good}/decide", content="decision=approve&who=Ada+L&note=ok")
    assert answer.status_code == 303 and answer.headers["location"] == "/"
    assert queue.get(good)["status"] == "approved" and queue.get(good)["decided_by"] == "Ada L"
    assert "Approved by Ada L" in client.get(f"/memo/{good}").text and client.get("/memo/999").status_code == 404
