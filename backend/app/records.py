import json
import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationError,
    field_validator,
)

from .auth import DB, STAFF, USER, hasher
from .database import audit, now, one, rows

router = APIRouter(prefix="/api")
Name = Annotated[str, Field(min_length=2, max_length=100)]
Description = Annotated[str, Field(min_length=2, max_length=700)]


def phone(value):
    digits = re.sub(r"[\s+().-]", "", value)
    # International contacts must explicitly include the country code.
    if value.strip().startswith("+") and not digits.startswith("92"):
        if re.fullmatch(r"\+[1-9][0-9]{7,14}", re.sub(r"[\s().-]", "", value)) and (
            not digits.startswith("1") or len(digits)==11
        ):
            return "+" + digits
        raise ValueError("Check the country code and complete phone number.")
    if digits.startswith("0092"):
        digits = digits[2:]
    if re.fullmatch(r"03\d{9}", digits):
        digits = "92" + digits[1:]
    if not re.fullmatch(r"923\d{9}", digits):
        raise ValueError("Use a Pakistani mobile number like 03001234567.")
    return "+" + digits


class Record(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Patient(Record):
    name: Name
    dob: date | None = None
    reported_age: int | None = Field(None, ge=0, le=120)
    phone: str
    gender: str | None = Field(None, max_length=35)
    address: str | None = Field(None, max_length=220)
    email: EmailStr | None = None
    active: bool = True
    _phone = field_validator("phone")(phone)

    @field_validator("dob")
    @classmethod
    def valid_date(cls, v):
        if v is not None and not date(1900, 1, 1) <= v <= now().date():
            raise ValueError("Check date of birth.")
        return v


class Doctor(Record):
    name: Name
    qualifications: Name
    specialty_id: int
    experience: int = Field(ge=0, le=80)
    duration: int = Field(ge=10, le=120)
    fee: int = Field(ge=0, le=1000000)
    schedule: dict[str, tuple[int, int, int, int]]
    leave_days: list[date]
    active: bool = True

    @field_validator("schedule")
    @classmethod
    def hours(cls, v):
        for key, (s, e, b, r) in v.items():
            if key not in list("012345") or not (
                540 <= s < e <= 1140 and (b == r == 0 or s <= b < r <= e)
            ):
                raise ValueError(
                    "Use 09:00–19:00 Mon–Sat and a break within working hours."
                )
        return v


class Specialty(Record):
    name: Name
    description: Description


class Service(Specialty):
    fee: int = Field(ge=0, le=1000000)


CONTACT = "What is your contact number?"
HOURS = "What are your opening hours?"


def public_number(value):
    if len(value) <= 32 and re.fullmatch(r"\+[1-9](?:[ ()-]*[0-9]){7,14}", value):
        return value


def contact(db):
    entry = one(db, "select answer from faqs where question=:q", q=CONTACT)
    return public_number(entry["answer"].strip()) if entry else None


class FAQ(Record):
    question: Description
    answer: Description


TYPES = {
    "doctors": Doctor,
    "patients": Patient,
    "specialties": Specialty,
    "services": Service,
    "faqs": FAQ,
}


@router.get("/records/{table}")
def records(table: str, u=USER, db=DB):
    if table not in TYPES:
        raise HTTPException(404)
    if u["doctor_id"] and table == "patients":
        return rows(
            db,
            "select id,name,dob,reported_age,age_on,gender from patients where id in (select patient_id from appointments where doctor_id=:d)",
            d=u["doctor_id"],
        )
    return rows(db, f"select * from {table} order by id")


@router.post("/records/{table}")
@router.put("/records/{table}/{rid}")
def save(table: str, data: dict, rid: int | None = None, u=STAFF, db=DB):
    if table not in TYPES:
        raise HTTPException(404)
    if table != "patients" and u["role"] != "Administrator":
        raise HTTPException(403)
    login = {}
    if table == "doctors" and not rid:
        login = {
            "username": (data.pop("login_username", "") or "").strip().lower(),
            "password": data.pop("login_password", "") or "",
        }
        if bool(login["username"]) != bool(login["password"]):
            raise HTTPException(
                422,
                "Give both a login username and password, or leave both "
                "blank to create the profile only.",
            )
        if login["username"]:
            if not re.fullmatch(r"[a-z0-9._-]{3,64}", login["username"]):
                raise HTTPException(
                    422,
                    "Login username must be 3-64 letters, numbers, dots, "
                    "dashes or underscores.",
                )
            if len(login["password"]) < 12:
                raise HTTPException(
                    422, "Login password must be at least 12 characters."
                )
            if one(
                db,
                "select id from users where username=:u",
                u=login["username"],
            ):
                raise HTTPException(
                    409,
                    "That username is already taken. Choose a different "
                    "username.",
                )
    try:
        item = TYPES[table].model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        error = e.errors()[0]
        raise HTTPException(422, f"{error['loc'][0]} · {error['msg']}") from None
    if (
        table == "faqs"
        and item["question"] == CONTACT
        and not public_number(item["answer"])
    ):
        raise HTTPException(422, "Enter a public phone number with + and country code.")
    old = None
    if rid:
        old = one(db, f"select * from {table} where id=:id for update", id=rid)
        if not old:
            raise HTTPException(404, "Record not found.")
        if (
            table == "faqs"
            and old["question"] in (CONTACT, HOURS)
            and old["question"] != item["question"]
        ):
            raise HTTPException(
                422, "Keep the public contact and hours questions unchanged."
            )
        if table in ("patients", "doctors"):
            upcoming = rows(
                db,
                f"select starts from appointments where {table[:-1]}_id=:id and starts>now() and status!='Cancelled'",
                id=rid,
            )
            for a in upcoming:
                if not item["active"]:
                    raise HTTPException(
                        409, "Move or cancel future visits before deactivating."
                    )
                if table == "doctors":
                    t = a["starts"]
                    m = t.hour * 60 + t.minute
                    s, e, b, r = item["schedule"].get(str(t.weekday()), [0] * 4)
                    if (
                        item["duration"] != old["duration"]
                        or t.date().isoformat() in item["leave_days"]
                        or not s <= m <= e - old["duration"]
                        or (m - s) % old["duration"]
                        or (m < r and m + old["duration"] > b)
                    ):
                        raise HTTPException(
                            409, "Schedule conflicts with an upcoming visit."
                        )
    if table == "patients":
        age = item["reported_age"]
        if (item["dob"] is None) == (age is None):
            raise HTTPException(
                422, "Provide the patient's age or existing birth date."
            )
        if old and old["dob"] is not None and item["dob"] is None:
            raise HTTPException(422, "Keep the patient's recorded birth date.")
        item["age_on"] = (
            None
            if age is None
            else (old["age_on"] if old and age == old["reported_age"] else now().date())
        )
    for k in ("schedule", "leave_days"):
        if k in item:
            item[k] = json.dumps(item[k])
    # Identifiers come exclusively from TYPES and validated model fields.
    if rid:
        sql = (
            f"update {table} set "
            + ",".join(f"{k}=:{k}" for k in item)
            + " where id=:rid returning *"
        )
    else:
        sql = (
            f"insert into {table} ({','.join(item)}) values ("
            + ",".join(":" + k for k in item)
            + ") returning *"
        )
    result = one(db, sql, **item, rid=rid)
    if login.get("username"):
        one(
            db,
            "insert into users(username,password_hash,name,role,doctor_id) "
            "values(:u,:p,:n,'Doctor',:d) returning id",
            u=login["username"],
            p=hasher.hash(login["password"]),
            n=result["name"],
            d=result["id"],
        )
        result = {**result, "login_username": login["username"]}
    audit(db, u["username"], f"{'Updated' if rid else 'Added'} {table} #{result['id']}")
    db.commit()
    return result
