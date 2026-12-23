import os

os.environ["CLINIC_TEST"] = "1"
import secrets
import pytest
from sqlalchemy import text
from fastapi.testclient import TestClient
from backend.app.database import engine, Session, one
from backend.app.main import app
from backend.app.auth import create_user, User, ATTEMPTS
from backend.scripts.seed import seed


@pytest.fixture(scope="session")
def accounts():
    assert engine.url.database == "medicare_test"
    with Session.begin() as db:
        assert one(
            db,
            "select current_database() as db,current_user as role,current_schema() as s",
        ) == dict(db="medicare_test", role="medicare_test_app", s="medicare")
        db.execute(
            text(
                "TRUNCATE medicare.users,medicare.patients,medicare.doctors,medicare.specialties,medicare.appointments,medicare.services,medicare.calls,medicare.faqs,medicare.audit,medicare.predictions RESTART IDENTITY"
            )
        )
        seed(db)
        roles = {}
        for name in ["Administrator", "Receptionist", "Doctor"]:
            roles[name] = dict(username=name, password=secrets.token_urlsafe(18))
            create_user(
                db,
                User(
                    name=name,
                    role=name,
                    doctor_id=1 if name == "Doctor" else None,
                    **roles[name],
                ),
            )
    return roles


@pytest.fixture
def client(accounts):
    ATTEMPTS.clear()
    with TestClient(app, headers={"x-clinic": "1"}) as c:
        assert c.post("/api/login", json=accounts["Administrator"]).status_code == 200
        yield c
