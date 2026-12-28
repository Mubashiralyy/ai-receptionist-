"""Staff-only forecasts. No patient information enters the training archive."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ml import demand

from .auth import DB, STAFF
from .database import now, rows
from .matching import active_doctors

router = APIRouter(prefix="/api/lab/demand")


def bundle():
    try:
        return demand.active()
    except (OSError, ValueError, KeyError):
        raise HTTPException(
            503,
            "Run the appointment demand trainer to create a matching model and dataset.",
        ) from None


@router.get("")
def overview(u=STAFF, db=DB):
    model = bundle()
    start = now().date()
    counts = rows(
        db,
        """select cast(starts as date) AS visit_day,count(*) AS n from appointments
        where status!='Cancelled' and starts>=:lo and starts<:hi group by 1""",
        lo=start,
        hi=start + timedelta(days=7),
    )
    recent = rows(
        db,
        """select cast(a.starts as date) as visit_day,s.name as specialty,
        count(*) filter (where a.status!='Cancelled') as n
        from appointments a join doctors d on a.doctor_id=d.id
        join specialties s on s.id=d.specialty_id
        where a.starts>=:lo and a.starts<:hi group by 1,2""",
        lo=start - timedelta(days=28),
        hi=start,
    )
    known_days = {row["visit_day"] for row in recent}
    history = {(day, label): 0 for day in known_days for label in model["labels"]}
    history.update({(r["visit_day"], r["specialty"]): r["n"] for r in recent})
    return demand.forecast(
        model,
        start,
        active_doctors(db),
        {r["visit_day"]: r["n"] for r in counts},
        history,
    )


@router.get("/dataset")
def dataset(u=STAFF):
    bundle()
    return FileResponse(
        demand.DATA, media_type="text/csv", filename="synthetic-appointments.csv"
    )
