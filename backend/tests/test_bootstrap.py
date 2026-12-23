from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.database import Session, engine, one
from backend.app.main import app
from backend.scripts.admin import bootstrap


def test_private_setup(accounts):
    assert engine.url.database == "medicare_test"
    with Session.begin() as db:
        one(
            db,
            "update users set role='Receptionist' where role='Administrator' returning id",
        )
    secret = uuid4().hex
    try:
        with (
            patch("builtins.input", side_effect=["Setup Test", "setup_test"]),
            patch("backend.scripts.admin.getpass", side_effect=[secret, secret]),
        ):
            bootstrap()
        with pytest.raises(SystemExit, match="already exists"):
            bootstrap()
        with TestClient(app, headers={"X-Clinic": "1"}) as browser:
            assert (
                browser.post(
                    "/api/login", json={"username": "setup_test", "password": secret}
                ).json()["role"]
                == "Administrator"
            )
            assert browser.post(
                "/api/password", json={"current": secret, "password": uuid4().hex}
            ).is_success
            assert browser.get("/api/me").status_code == 401
    finally:
        with Session.begin() as db:
            one(
                db,
                "update users set role='Administrator' where username='administrator' returning id",
            )
            one(
                db,
                "update users set active=false,role='Receptionist' where username='setup_test' returning id",
            )
