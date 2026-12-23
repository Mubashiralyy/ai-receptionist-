from fastapi.testclient import TestClient

from backend.app.auth import ATTEMPTS
from backend.app.database import Session, one
from backend.app.dialogue import respond
from backend.app.main import app
from backend.app.records import CONTACT, contact


def test_guest_access(accounts):
    ATTEMPTS.clear()
    with TestClient(app, headers={"x-clinic": "1"}) as guest:
        page = guest.get("/api/clinic").json()
        assert set(page) == {"services", "specialties", "hours", "phone"}
        assert page["phone"] == "+1 (240) 212-3188"
        assert len(page["services"]) >= 18
        assert len(page["specialties"]) >= 8
        assert "9:00 am" in page["hours"]
        assert set(page["services"][0]) == {"name", "description", "fee"}
        assert set(page["specialties"][0]) == {"name", "description", "low", "high"}
        for path in (
            "records/patients",
            "records/faqs",
            "appointments",
            "calls",
            "audit",
        ):
            assert guest.get("/api/" + path).status_code == 401
        assert guest.post("/api/calls").status_code == 401
        with Session() as db:
            counts = "select (select count(*) from calls) calls, (select count(*) from appointments) visits"
            before = one(db, counts)
            for query, match in [
                ("When do you open?", "9 am"),
                ("What is your contact number?", page["phone"]),
                ("Are you open Sundays?", "closed"),
                ("How much is an ECG?", "1,300"),
                ("What is the fee for General Medicine?", "1,600"),
                ("What specialties do you have?", "Cardiology"),
                ("Cancel my appointment", "personal requests"),
                ("Book for Friday", "personal requests"),
                ("Should I take antibiotics?", "qualified clinician"),
                ("Book now I have chest pain", "emergency services"),
            ]:
                result = guest.post("/api/clinic/ask", json={"text": query})
                assert match in result.json()["reply"]
            for bad in [" ", "x" * 601]:
                assert (
                    guest.post("/api/clinic/ask", json={"text": bad}).status_code == 422
                )
            assert one(db, counts) == before


def test_directory_follows_staff_edits(client):
    def edit(table, record, **changes):
        data = {key: value for key, value in record.items() if key != "id"}
        return client.put(
            f"/api/records/{table}/{record['id']}", json={**data, **changes}
        )

    service = next(
        row
        for row in client.get("/api/records/services").json()
        if row["name"] == "ECG"
    )
    faqs = {row["question"]: row for row in client.get("/api/records/faqs").json()}
    hours = faqs["What are your opening hours?"]
    assert edit("faqs", faqs[CONTACT], answer="not a number").status_code == 422
    try:
        assert edit("services", service, fee=1777).is_success
        assert edit("faqs", hours, answer="Closed for maintenance today").is_success
        view = client.get("/api/clinic").json()
        assert view["hours"] == "Closed for maintenance today"
        assert next(s for s in view["services"] if s["name"] == "ECG")["fee"] == 1777
        for text, expected in [
            ("When do you open?", view["hours"]),
            ("ECG cost", "1,777"),
        ]:
            assert (
                expected
                in client.post("/api/clinic/ask", json={"text": text}).json()["reply"]
            )
    finally:
        assert edit("services", service).is_success
        assert edit("faqs", hours).is_success


def test_contact_number_is_public_only_in_international_format(accounts):
    with Session() as db:
        for value, expected in [
            ("contact the desk", None),
            ("+1 (202) 555-0123", "+1 (202) 555-0123"),
            ("+12025550123 ext 45", None),
            ("+12025550123?x", None),
            ("+1 23", None),
        ]:
            one(
                db,
                "update faqs set answer=:answer where question=:q returning id",
                q=CONTACT,
                answer=value,
            )
            assert contact(db) == expected
            if expected:
                assert expected in respond(
                    db, {"state": {}}, "What is your phone number?"
                )
