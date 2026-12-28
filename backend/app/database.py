import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("Asia/Karachi")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / (".env.test" if os.getenv("CLINIC_TEST") == "1" else ".env"),
        extra="ignore",
    )
    database_url: str
    jwt_secret: str = Field(min_length=40)
    voice_secret: str = Field(min_length=40)
    emergency_number: str = ""
    cookie_secure: bool = False
    groq_api_key: str = Field(default="", repr=False)
    groq_replies: bool = False
    # LLM second opinion for unclear intent only; see intent_fallback.py.
    # On by default when a Groq key exists. It never receives digits or
    # personal details. Disable with GROQ_INTENT_FALLBACK=false.
    groq_intent_fallback: bool = True
    groq_model: str = "openai/gpt-oss-20b"


settings = Settings()
if os.getenv("CLINIC_TEST") == "1":
    # Test sessions always run offline, even if a shell has provider credentials.
    settings.groq_replies = False
    settings.groq_intent_fallback = False
    settings.groq_api_key = ""
elif (settings.groq_replies or settings.groq_intent_fallback) and not settings.groq_api_key:
    settings.groq_api_key = (
        dotenv_values(ROOT / "voice_agent/.env", interpolate=False).get("GROQ_API_KEY")
        or ""
    )
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"options": "-c timezone=Asia/Karachi"},
)
if engine.url.drivername != "postgresql+psycopg" or (
    os.getenv("CLINIC_TEST") == "1"
    and (
        engine.url.database != "medicare_test"
        or engine.url.username != "medicare_test_app"
        or engine.url.host != "127.0.0.1"
    )
):
    raise RuntimeError(
        "Invalid PostgreSQL target. Test mode requires isolated local medicare_test."
    )
Session = sessionmaker(engine)


def database():
    with Session() as db:
        yield db


def now():
    return datetime.now(TZ)


def rows(db, statement, **params):
    return [dict(r) for r in db.execute(text(statement), params).mappings()]


def one(db, statement, **params):
    return next(iter(rows(db, statement, **params)), None)


def audit(db, actor, action):
    db.execute(
        text("insert into audit(actor,action) values(:a,:b)"), {"a": actor, "b": action}
    )
