from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from backend.app.database import Session, one, now


def start(weeks=12):
    today = now()
    return (today + timedelta(days=7 * weeks - today.weekday())).replace(
        hour=10, minute=0, second=0, microsecond=0
    )


def raw_visit(db, when, doc=1, patient=1, duration=30):
    return one(
        db,
        """insert into appointments(doctor_id,patient_id,starts,ends,source,request_id,status)
        values(:d,:p,:s,:e,'Administrator',:r,'Booked') returning id""",
        d=doc,
        p=patient,
        s=when,
        e=when + timedelta(minutes=duration),
        r=uuid4(),
    )


def test_gist_prevents_overlaps_without_service(accounts):
    with Session() as db:
        raw_visit(db, start())
        # Doctor 2 accepts a grid staggered by 15 minutes.
        db.execute(text("update doctors set duration=15 where id=2"))
        for doctor, patient, mins in [(1, 2, 0), (2, 1, 15)]:
            with pytest.raises(IntegrityError) as err, db.begin_nested():
                raw_visit(
                    db,
                    start() + timedelta(minutes=mins),
                    doctor,
                    patient,
                    15 if mins else 30,
                )
            assert err.value.orig.sqlstate == "23P01"
        raw_visit(db, start() + timedelta(minutes=30))
        db.rollback()


def test_db_schedule_and_leave(accounts):
    with Session() as db:
        db.execute(
            text(
                "update doctors set leave_days=jsonb_build_array(cast(:day as text)) where id=1"
            ),
            {"day": start(14).date().isoformat()},
        )
        for value in [
            start(14),
            start(12).replace(hour=8),
            start(12).replace(hour=13),
            start(-1),
            start() + timedelta(days=6),
        ]:
            with pytest.raises(IntegrityError) as err, db.begin_nested():
                raw_visit(db, value)
            assert err.value.orig.sqlstate == "23514"
        db.rollback()


def test_account_revocation(client, accounts):
    from fastapi.testclient import TestClient
    from backend.app.main import app

    with TestClient(app, headers={"x-clinic": "1"}) as desk:
        identity = desk.post("/api/login", json=accounts["Receptionist"]).json()
        path = "/api/users/" + str(identity["id"])
        assert client.patch(path).is_success
        assert desk.get("/api/me").status_code == 401
        assert client.patch(path).is_success
        assert desk.get("/api/me").status_code == 401


def test_review_gate(client):
    result = client.post("/api/lab", json={"text": "would you call me back"}).json()
    path = f"/api/lab/{result['id']}?label=human_assistance"
    assert client.patch(path + "&approve=true").status_code == 409
    assert client.patch(path).json()["reviewed"] is False
    assert client.patch(path + "&approve=true").json()["reviewed"] is True
    assert client.patch(path).status_code == 409


def test_changed_schedule(client):
    d = client.get("/api/records/doctors").json()[0]
    d.pop("id")
    d["schedule"]["0"] = [600, 1020, 800, 810]
    d["active"] = False
    assert client.put("/api/records/doctors/1", json=d).status_code == 409


def test_emergency_during_message(client):
    state = client.post("/api/calls").json()
    path = "/api/calls/" + state["id"]
    assert client.post(path, json={"text": "I want a human", "turn": 1}).is_success
    result = client.post(path, json={"text": "he is unconscious", "turn": 3}).json()
    assert result["done"] and result["outcome"] == "Emergency advice"
    assert client.post(path, json={"text": "yes", "turn": 3}).status_code == 409
