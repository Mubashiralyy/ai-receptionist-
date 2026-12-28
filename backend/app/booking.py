from datetime import date, datetime, time, timedelta
from secrets import randbelow
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from .auth import DB, STAFF, USER
from .database import TZ, audit, now, one, rows

router = APIRouter(prefix="/api")


def slots(db, doc, day, patient=None):
    d = one(db, "select * from doctors where id=:id and active", id=doc)
    if not d or day < now().date() or day.isoformat() in d["leave_days"]:
        return []
    plan = d["schedule"].get(str(day.weekday()))
    if not plan:
        return []
    start, end, pause, resume = plan
    midnight = datetime.combine(day, time(), TZ)
    busy = rows(
        db,
        """select starts,ends from appointments where (doctor_id=:d or patient_id=:p)
    and status!='Cancelled' and ends>:lo and starts<:hi""",
        d=doc,
        p=patient,
        lo=midnight,
        hi=midnight + timedelta(days=1),
    )
    result = []
    for m in range(start, end - d["duration"] + 1, d["duration"]):
        if m < resume and m + d["duration"] > pause:
            continue
        s = midnight + timedelta(minutes=m)
        e = s + timedelta(minutes=d["duration"])
        if s > now() and not any(s < b["ends"] and e > b["starts"] for b in busy):
            result.append(s)
    return result


def reserve(db, doc, patient, start, source, request_id, call=None, original=None, *, reason=None, age=None):
    start = start.astimezone(TZ)
    doctor = one(
        db, "select duration from doctors where id=:d and active for update", d=doc
    )
    record = one(
        db, "select dob from patients where id=:p and active for update", p=patient
    )
    if not doctor or not record:
        raise HTTPException(409, "Choose an active doctor and patient.")
    if start not in slots(db, doc, start.date(), patient):
        raise HTTPException(409, "That slot is unavailable. Choose another time.")
    end = start + timedelta(minutes=doctor["duration"])
    if original:
        return one(
            db,
            "update appointments set starts=:s,ends=:e,status='Booked' where id=:id returning *",
            s=start,
            e=end,
            id=original,
        )
    return one(
        db,
        """insert into appointments(doctor_id,patient_id,starts,ends,source,request_id,call_id,status,voice_reference,visit_reason,age_at_booking)
        values(:d,:p,:s,:e,:src,:r,:c,'Booked',:ref,:reason,:age) returning *""",
        d=doc,
        p=patient,
        s=start,
        e=end,
        src=source,
        r=request_id,
        c=call,
        reason=(reason or "").strip() or None,
        age=age,
        ref=100000000 + randbelow(900000000) if record["dob"] is None else None,
    )


def change(db, aid, status=None, start=None, doctor=None, expected=None):
    visit = one(db, "select * from appointments where id=:a for update", a=aid)
    if not visit or (doctor and visit["doctor_id"] != doctor):
        raise HTTPException(404, "Visit not found.")
    if visit["status"] not in ("Booked", "Confirmed") or (
        expected and visit["starts"] != expected
    ):
        raise HTTPException(409, "The appointment changed. Refresh before continuing.")
    future = visit["starts"] > now()
    if start:
        if not future:
            raise HTTPException(409, "Only future visits can be moved.")
        return reserve(
            db,
            visit["doctor_id"],
            visit["patient_id"],
            start,
            visit["source"],
            visit["request_id"],
            original=aid,
        )
    if status not in (
        ["Confirmed", "Cancelled"] if future else ["No-show", "Completed", "Cancelled"]
    ):
        raise HTTPException(409, "Status incompatible with visit time.")
    return one(
        db, "update appointments set status=:s where id=:a returning *", s=status, a=aid
    )


class NewVisit(BaseModel):
    doctor_id: int
    patient_id: int
    starts: AwareDatetime
    request_id: UUID
    visit_reason: str | None = Field(default=None, max_length=180)


class UpdateVisit(BaseModel):
    status: Literal["Confirmed", "Cancelled", "Completed", "No-show"] | None = None
    starts: AwareDatetime | None = None
    expected: AwareDatetime


@router.get("/slots")
def free(doctor: int, day: date, patient: int | None = None, u=STAFF, db=DB):
    return slots(db, doctor, day, patient)


@router.get("/appointments")
def visits(u=USER, db=DB):
    return rows(
        db,
        """select a.id,a.doctor_id,a.patient_id,a.starts,a.ends,a.status,a.source,a.call_id,a.voice_reference,
          p.name patient,d.name doctor,s.name specialty from appointments a
    join patients p on p.id=a.patient_id join doctors d on d.id=a.doctor_id
    join specialties s on d.specialty_id=s.id where (:d=0 or d.id=:d) order by a.starts""",
        d=u["doctor_id"] or 0,
    )


@router.get("/appointments/{aid}")
def visit_details(aid: int, u=USER, db=DB):
    """Read one visit within the signed-in user's appointment scope."""
    clinical = u["role"] == "Doctor"
    visit = one(
        db,
        """select a.id, a.voice_reference, a.status, a.starts, a.ends, a.source,
           a.visit_reason, a.age_at_booking, p.name patient, d.name doctor, s.name specialty,
           case when :staff then p.phone end as phone,
           p.reported_age, p.age_on,
           extract(year from age(cast(a.starts at time zone 'Asia/Karachi' as date), p.dob))::integer as age_at_visit
           from appointments a join doctors d on d.id=a.doctor_id
           join specialties s on s.id=d.specialty_id join patients p on p.id=a.patient_id
           where a.id=:aid and (:staff or a.doctor_id=:doctor)""",
        aid=aid, staff=not clinical, doctor=u["doctor_id"],
    )
    if not visit:
        raise HTTPException(404, "Visit not found.")
    if clinical:
        visit.pop("phone", None)
    return visit


@router.post("/appointments")
def book(data: NewVisit, u=STAFF, db=DB):
    a = reserve(
        db, data.doctor_id, data.patient_id, data.starts, u["role"], data.request_id, reason=data.visit_reason
    )
    audit(db, u["username"], f"Booked visit #{a['id']}")
    db.commit()
    return a


@router.patch("/appointments/{aid}")
def update(aid: int, data: UpdateVisit, u=USER, db=DB):
    if u["doctor_id"] and (data.starts or data.status not in ("Completed", "No-show")):
        raise HTTPException(403, "Doctor can record attendance only.")
    if bool(data.starts) == bool(data.status):
        raise HTTPException(422, "Choose one change.")
    result = change(db, aid, data.status, data.starts, u["doctor_id"], data.expected)
    audit(db, u["username"], f"Visit #{aid} · {data.status or 'Rescheduled'}")
    db.commit()
    return result
