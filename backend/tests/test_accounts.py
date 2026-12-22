import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["ACCOUNTS_TEST_OUTBOX"] = "1"
os.environ["AUTH_SECRET"] = "test-secret"
os.environ["ADMIN_EMAILS"] = "admin1@example.com, admin2@example.com"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.testclient import TestClient

from app import accounts
from app.accounts import OUTBOX, alert_from_request, init_accounts, router
from app.triage import check_crisis, check_emergency


@pytest.fixture()
def client(tmp_path):
    init_accounts(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    OUTBOX.clear()
    accounts._limit.hits.clear()
    app = FastAPI()
    app.include_router(router)

    @app.post("/decompose-task")                 # same hook as in the real app.py
    def decompose(req: dict, request: Request, background_tasks: BackgroundTasks):
        goal = req.get("goal", "")
        if check_crisis(goal):
            alert_from_request(request, "self_harm", background_tasks)
            return {"is_crisis": True}
        if check_emergency(goal):
            alert_from_request(request, "emergency", background_tasks)
            return {"is_emergency": True}
        return {"ok": True}

    return TestClient(app)


def sign_in(client, email="asha@example.com"):
    OUTBOX.clear()
    accounts._limit.hits.clear()
    assert client.post("/auth/request-code", json={"email": email}).status_code == 200
    code = re.search(r"code is (\d{6})", OUTBOX[-1]["text"]).group(1)
    r = client.post("/auth/verify", json={"email": email, "code": code})
    assert r.status_code == 200
    return r.json()["token"], {"Authorization": "Bearer " + r.json()["token"]}


PROFILE = {"name": "Asha Rao", "phone": "98765 43210", "family_name": "Mother", "family_phone": "09123456789", "alerts_consent": True}


def test_code_login_and_new_user_is_incomplete(client):
    token, h = sign_in(client)
    me = client.get("/me", headers=h).json()
    assert me["email"] == "asha@example.com" and me["profile_complete"] is False


def test_wrong_code_and_code_burns_after_five_tries(client):
    client.post("/auth/request-code", json={"email": "a@b.co"})
    for _ in range(5):
        assert client.post("/auth/verify", json={"email": "a@b.co", "code": "000000"}).status_code == 400
    r = client.post("/auth/verify", json={"email": "a@b.co", "code": "000000"})
    assert r.status_code == 400 and "expired" in r.json()["detail"].lower() or "new one" in r.json()["detail"].lower()


def test_code_cannot_be_asked_twice_within_30_seconds(client):
    assert client.post("/auth/request-code", json={"email": "a@b.co"}).status_code == 200
    assert client.post("/auth/request-code", json={"email": "a@b.co"}).status_code == 429


def test_bad_email_rejected(client):
    assert client.post("/auth/request-code", json={"email": "nope"}).status_code == 400


def test_consent_is_required_the_first_time(client):
    _, h = sign_in(client)
    r = client.put("/me", headers=h, json={**PROFILE, "alerts_consent": False})
    assert r.status_code == 400 and "agree" in r.json()["detail"].lower()
    r = client.put("/me", headers=h, json=PROFILE)
    assert r.status_code == 200 and r.json()["profile_complete"] is True
    assert r.json()["phone"] == "+919876543210" and r.json()["family_phone"] == "+919123456789"


def test_phone_and_family_validation(client):
    _, h = sign_in(client)
    assert client.put("/me", headers=h, json={**PROFILE, "phone": "123"}).status_code == 400
    assert client.put("/me", headers=h, json={**PROFILE, "family_name": ""}).status_code == 400
    assert client.put("/me", headers=h, json={**PROFILE, "family_phone": ""}).status_code == 400
    ok = client.put("/me", headers=h, json={**PROFILE, "family_name": "", "family_phone": ""})
    assert ok.status_code == 200                      # the trusted person is optional


def test_requires_sign_in(client):
    assert client.get("/me").status_code == 401
    assert client.post("/alerts", json={"kind": "sos"}).status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_sos_alert_emails_admins_without_any_message_text(client):
    _, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    OUTBOX.clear()
    r = client.post("/alerts", headers=h, json={"kind": "sos"}).json()
    assert r["notified"] is True
    mail = OUTBOX[-1]
    assert mail["to"] == ["admin1@example.com", "admin2@example.com"]
    assert "Asha Rao" in mail["text"] and "+919876543210" in mail["text"] and "Mother (+919123456789)" in mail["text"]
    assert "SOS pressed" in mail["subject"]
    assert "not included" in mail["text"]


def test_same_alert_is_not_repeated_within_five_minutes(client):
    _, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    assert client.post("/alerts", headers=h, json={"kind": "sos"}).json()["notified"] is True
    again = client.post("/alerts", headers=h, json={"kind": "sos"}).json()
    assert again["notified"] is False and again["reason"] == "recent"
    assert client.post("/alerts", headers=h, json={"kind": "self_harm"}).json()["notified"] is True   # a different kind still goes


def test_no_email_when_the_person_switched_alerts_off(client):
    _, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    client.put("/me", headers=h, json={**PROFILE, "alerts_consent": False})
    OUTBOX.clear()
    r = client.post("/alerts", headers=h, json={"kind": "sos"}).json()
    assert r == {"ok": True, "notified": False, "reason": "not_agreed"} and OUTBOX == []


def test_unknown_alert_kind_rejected(client):
    _, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    assert client.post("/alerts", headers=h, json={"kind": "spam"}).status_code == 400


def test_decompose_hook_alerts_for_crisis_and_emergency_only_when_signed_in(client):
    _, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    OUTBOX.clear()
    assert client.post("/decompose-task", json={"goal": "I want to die"}).json()["is_crisis"] is True    # no token: nothing sent
    assert [m for m in OUTBOX if "alert" in m["subject"].lower()] == []
    client.post("/decompose-task", headers=h, json={"goal": "I want to kill myself"})
    client.post("/decompose-task", headers=h, json={"goal": "I have chest pain"})
    client.post("/decompose-task", headers=h, json={"goal": "tidy my desk"})
    subjects = [m["subject"] for m in OUTBOX]
    assert len(subjects) == 2 and "Self-harm" in subjects[0] and "emergency" in subjects[1]
    assert not any("kill myself" in m["text"] or "chest pain" in m["text"] for m in OUTBOX)   # message text never sent


def test_delete_account_removes_everything(client):
    token, h = sign_in(client)
    client.put("/me", headers=h, json=PROFILE)
    client.post("/alerts", headers=h, json={"kind": "sos"})
    assert client.delete("/me", headers=h).status_code == 200
    assert client.get("/me", headers=h).status_code == 401
    with accounts._Session() as db:
        assert db.scalars(accounts.select(accounts.User)).all() == []
        assert db.scalars(accounts.select(accounts.Alert)).all() == []


def test_logout_ends_the_session(client):
    token, h = sign_in(client)
    client.post("/auth/logout", headers=h)
    assert client.get("/me", headers=h).status_code == 401


def test_expired_session_rejected(client):
    token, h = sign_in(client)
    with accounts._Session() as db:
        for s in db.scalars(accounts.select(accounts.SessionRow)).all():
            s.expires_at = accounts._now() - accounts.timedelta(minutes=1)
        db.commit()
    assert client.get("/me", headers=h).status_code == 401