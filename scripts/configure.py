"""One-time setup on the existing PostgreSQL 18 installation. Run from repo root."""

from getpass import getpass
from pathlib import Path
import secrets
import psycopg
from psycopg import sql


def provision(test=False):
    name = "medicare_test" if test else "medicare_clinic"
    role = "medicare_test_app" if test else "medicare_app"
    target = Path(".env.test" if test else ".env")
    if target.exists():
        print(f"Keeping existing {target}")
        return
    with psycopg.connect(dbname="medicare_clinic", autocommit=True, **args) as root:
        if root.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            raise SystemExit(f"Existing role {role}. No credentials changed.")
        if test:
            if root.execute(
                "SELECT 1 FROM pg_database WHERE datname='medicare_test'"
            ).fetchone():
                raise SystemExit(
                    "Existing test database. Inspect it manually before proceeding."
                )
            root.execute("CREATE DATABASE medicare_test")
    with psycopg.connect(dbname=name, **args) as db:
        print(
            db.execute(
                "SELECT current_database(),current_user,pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()"
            ).fetchone()
        )
        tables = db.execute(
            "SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')"
        ).fetchall()
        print("User tables", tables)
        if tables:
            raise SystemExit("Nonempty database. Review before setup.")
        secret = secrets.token_urlsafe(40)
        ident = sql.Identifier(role)
        db.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
            ).format(ident, sql.Literal(secret))
        )
        db.execute(sql.SQL("CREATE SCHEMA medicare AUTHORIZATION {}").format(ident))
        db.execute(
            sql.SQL("ALTER ROLE {} IN DATABASE {} SET search_path = medicare").format(
                ident, sql.Identifier(name)
            )
        )
        with target.open("x", encoding="utf8") as f:
            print(
                f"DATABASE_URL=postgresql+psycopg://{role}:{secret}@127.0.0.1:5432/{name}",
                file=f,
            )
            print("JWT_SECRET=" + secrets.token_urlsafe(48), file=f)
            print("VOICE_SECRET=" + secrets.token_urlsafe(48), file=f)
    with psycopg.connect(
        host="127.0.0.1", port=5432, dbname=name, user=role, password=secret
    ) as check:
        print(
            check.execute(
                "SELECT current_database(),current_user,current_schema()"
            ).fetchone()
        )


if __name__ == "__main__":
    args = dict(
        user="postgres",
        host="127.0.0.1",
        port=5432,
        password=getpass("Local postgres password: "),
        connect_timeout=5,
    )
    provision()
    provision(True)
