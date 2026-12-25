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
    return demand.forecast(
        model, start, active_doctors(db), {r["visit_day"]: r["n"] for r in counts}
    )


@router.get("/dataset")
def dataset(u=STAFF):
    bundle()
    return FileResponse(
        demand.DATA, media_type="text/csv", filename="synthetic-appointments.csv"
    )
