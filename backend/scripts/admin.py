from getpass import getpass
from backend.app.database import Session, one, audit
from backend.app.auth import User, create_user


def bootstrap():
    with Session.begin() as db:
        one(db, "select pg_advisory_xact_lock(91014)")
        if one(db, "select 1 from users where role='Administrator'"):
            raise SystemExit("Administrator already exists. Use Staff accounts.")
        name = input("Display name: ").strip()
        username = input("Username: ").strip()
        password = getpass("New password (12+ characters): ")
        if len(password) < 12 or password != getpass("Confirm password: "):
            raise SystemExit("Password mismatch or too short.")
        try:
            data = User(
                name=name, username=username, password=password, role="Administrator"
            )
        except ValueError:
            raise SystemExit("Check name, username and password length.") from None
        create_user(db, data)
        audit(db, "Setup", "First administrator created")


if __name__ == "__main__":
    bootstrap()
    print(
        "Administrator created. Sign in at http://127.0.0.1:5173 using the username and password you just chose."
    )
