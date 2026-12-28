import time
from collections import defaultdict, deque
from threading import Lock
from typing import Literal
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from .database import database, settings, one, rows, audit

router = APIRouter(prefix="/api")
DB = Depends(database)
hasher = PasswordHasher(memory_cost=32768, parallelism=2)
ATTEMPTS = defaultdict(deque)
LOCK = Lock()
PUBLIC = "id,username,name,role,doctor_id,active"


def check_rate(key, limit=10):
    with LOCK:
        attempts = ATTEMPTS[key]
        while attempts and attempts[0] < time.monotonic() - 60:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(429, "Too many attempts. Please wait a minute.")
        attempts.append(time.monotonic())


def verify(stored, raw):
    try:
        return hasher.verify(stored, raw)
    except VerifyMismatchError:
        return False


def current(request: Request, db=DB):
    try:
        claims = jwt.decode(
            request.cookies.get("session", ""),
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "v"]},
        )
        user = one(
            db,
            f"select {PUBLIC} from users where id=:id and active and version=:v",
            id=int(claims["sub"]),
            v=claims["v"],
        )
        if user:
            return user
    except jwt.InvalidTokenError:
        pass
    raise HTTPException(401, "Please sign in again.")


USER = Depends(current)


def staff(u=USER):
    if u["role"] == "Doctor":
        raise HTTPException(403, "Front desk access required.")
    return u


def admin(u=USER):
    if u["role"] != "Administrator":
        raise HTTPException(403, "Administrator required.")
    return u


STAFF = Depends(staff)
ADMIN = Depends(admin)


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class User(Login):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,64}$")
    password: str = Field(min_length=12, max_length=256)
    name: str = Field(min_length=2, max_length=80)
    role: Literal["Administrator", "Receptionist", "Doctor"]
    doctor_id: int | None = None


class Change(BaseModel):
    current: str = Field(max_length=256)
    password: str = Field(min_length=12, max_length=256)


def create_user(db, data):
    if (data.role == "Doctor") != (data.doctor_id is not None):
        raise HTTPException(422, "Link a doctor profile for the Doctor role only.")
    if one(db, "select id from users where username=:u", u=data.username.lower()):
        raise HTTPException(
            409, "That username is already taken. Choose a different username."
        )
    if data.doctor_id is not None:
        doctor = one(
            db, "select id,active from doctors where id=:d", d=data.doctor_id
        )
        if not doctor:
            raise HTTPException(422, "That doctor profile does not exist.")
        if not doctor["active"]:
            raise HTTPException(422, "That doctor profile is inactive.")
        if one(db, "select id from users where doctor_id=:d", d=data.doctor_id):
            raise HTTPException(
                409,
                "That doctor profile already has a login account. "
                "Choose a doctor without a login, or add a new doctor "
                "from the Doctors page.",
            )
    return one(
        db,
        f"insert into users(username,password_hash,name,role,doctor_id) values(:u,:p,:n,:r,:d) returning {PUBLIC}",
        u=data.username.lower(),
        p=hasher.hash(data.password),
        n=data.name,
        r=data.role,
        d=data.doctor_id,
    )


@router.post("/login")
def login(data: Login, response: Response, request: Request, db=DB):
    key = ("login", request.client.host)
    check_rate(key)
    u = one(
        db,
        "select * from users where username=:name and active",
        name=data.username.lower(),
    )
    if not u or not verify(u["password_hash"], data.password):
        audit(db, "Authentication", "Failed sign-in")
        db.commit()
        raise HTTPException(401, "Invalid credentials or inactive account.")
    with LOCK:
        ATTEMPTS.pop(key, None)
    token = jwt.encode(
        {"sub": str(u["id"]), "v": u["version"], "exp": int(time.time()) + 3600},
        settings.jwt_secret,
        algorithm="HS256",
    )
    response.set_cookie(
        "session",
        token,
        max_age=3600,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path="/api",
    )
    audit(db, u["username"], "Signed in")
    db.commit()
    return {k: u[k] for k in PUBLIC.split(",")}


@router.get("/me")
def me(u=USER):
    return u


def revoke(db, u, response):
    one(db, "update users set version=version+1 where id=:id returning id", id=u["id"])
    db.commit()
    response.delete_cookie("session", path="/api")
    return {"ok": True}


@router.post("/logout")
def logout(response: Response, u=USER, db=DB):
    audit(db, u["username"], "Signed out")
    return revoke(db, u, response)


@router.post("/password")
def change(data: Change, response: Response, u=USER, db=DB):
    check_rate(("password", u["id"]))
    if not verify(
        one(db, "select password_hash from users where id=:id for update", id=u["id"])[
            "password_hash"
        ],
        data.current,
    ):
        raise HTTPException(400, "Current password is incorrect.")
    one(
        db,
        "update users set password_hash=:pw where id=:id returning id",
        pw=hasher.hash(data.password),
        id=u["id"],
    )
    audit(db, u["username"], "Changed password")
    return revoke(db, u, response)


@router.get("/users")
def users(u=ADMIN, db=DB):
    return rows(db, f"select {PUBLIC} from users order by id")


@router.post("/users")
def add(data: User, u=ADMIN, db=DB):
    record = create_user(db, data)
    audit(db, u["username"], "Created account " + record["username"])
    db.commit()
    return record


@router.patch("/users/{uid}")
def toggle(uid: int, u=ADMIN, db=DB):
    if uid == u["id"]:
        raise HTTPException(400, "Cannot deactivate your own account.")
    record = one(
        db,
        "update users set active=not active,version=version+1 where id=:id returning username,active",
        id=uid,
    )
    if not record:
        raise HTTPException(404, "Unknown account.")
    audit(
        db,
        u["username"],
        ("Activated " if record["active"] else "Deactivated ") + record["username"],
    )
    db.commit()
    return record
