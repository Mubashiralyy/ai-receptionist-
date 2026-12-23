from datetime import date, datetime, time, timedelta
from uuid import UUID
from typing import Literal
from pydantic import BaseModel, AwareDatetime
from fastapi import APIRouter, HTTPException
from .auth import STAFF, USER, DB
from .database import now, TZ, one, rows, audit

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


def reserve(db, doc, patient, start, source, request_id, call=None, original=None):
    start = start.astimezone(TZ)
    doctor = one(
        db, "select duration from doctors where id=:d and active for update", d=doc
    )
    if not doctor or not one(
        db, "select 1 from patients where id=:p and active for update", p=patient
    ):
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
        """insert into appointments(doctor_id,patient_id,starts,ends,source,request_id,call_id,status)
        values(:d,:p,:s,:e,:src,:r,:c,'Booked') returning *""",
        d=doc,
        p=patient,
        s=start,
        e=end,
        src=source,
        r=request_id,
        c=call,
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
        """select a.*,p.name patient,d.name doctor,s.name specialty from appointments a
    join patients p on p.id=a.patient_id join doctors d on d.id=a.doctor_id
    join specialties s on d.specialty_id=s.id where (:d=0 or d.id=:d) order by a.starts""",
        d=u["doctor_id"] or 0,
    )


@router.post("/appointments")
def book(data: NewVisit, u=STAFF, db=DB):
    a = reserve(
        db, data.doctor_id, data.patient_id, data.starts, u["role"], data.request_id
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
