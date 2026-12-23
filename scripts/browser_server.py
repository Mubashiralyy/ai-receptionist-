"""Start only against the isolated test database, after pytest."""

import os
import secrets
from pathlib import Path

os.environ["CLINIC_TEST"] = "1"
import uvicorn
from backend.app.database import Session, engine, one
from backend.app.auth import create_user, User

if __name__ == "__main__":
    assert engine.url.database == "medicare_test"
    secret = secrets.token_urlsafe(24)
    with Session.begin() as db:
        assert one(db, "select current_database() as n")["n"] == "medicare_test"
        username = "qa_" + secrets.token_hex(4)
        create_user(
            db,
            User(
                username=username,
                password=secret,
                role="Administrator",
                name="Mubashir Ahmed",
            ),
        )
    local = Path(".local")
    local.mkdir(exist_ok=True)
    (local / "browser.txt").write_text(username + " " + secret)
    try:
        uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8010)
    finally:
        with Session.begin() as db:
            one(
                db,
                "update users set active=false where username=:n returning id",
                n=username,
            )
