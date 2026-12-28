"""Aggregate call activity for clinic staff without transmitting caller messages."""

import csv
import json
from collections import Counter
from datetime import timedelta
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from ml.training.corpus import ROOT, digest

from .auth import DB, STAFF
from .calls import BROWSER_IDLE_SECONDS, PHONE_IDLE_SECONDS
from .database import now, one, rows

router = APIRouter(prefix="/api")
STUDY = ROOT / "evaluation/v3"
DATA = STUDY / "labeled_dataset.csv"
REPORT = STUDY / "experiments.json"


@lru_cache(maxsize=1)
def study(data_stamp, report_stamp):
    report = json.loads(REPORT.read_text(encoding="utf8"))
    if digest(DATA) != report["sha256"]:
        raise ValueError("Changed dataset")
    with DATA.open(encoding="utf8", newline="") as f:
        counts = Counter(
            row["label"] for row in csv.DictReader(f) if row["split"] == "train"
        )
    if sum(counts.values()) != report["splits"]["train"]:
        raise ValueError("Wrong train count")
    return {**report, "training_counts": counts}


@router.get("/lab/experiments")
def experiments(u=STAFF):
    try:
        return study(DATA.stat().st_mtime_ns, REPORT.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError):
        raise HTTPException(
            503, "Rebuild the model comparison and verify its dataset."
        ) from None


@router.get("/lab/experiments/dataset")
def training_archive(u=STAFF):
    experiments(u)
    return FileResponse(
        DATA, media_type="text/csv", filename="expanded-synthetic-intents.csv"
    )


def limits():
    current = now()
    return {
        "browser": current - timedelta(seconds=BROWSER_IDLE_SECONDS),
        "telephone": current - timedelta(seconds=PHONE_IDLE_SECONDS),
    }


ACTIVE = """outcome='In progress' and updated >=
    case when channel='Browser' then :browser else :telephone end"""


@router.get("/insights/live")
def live(u=STAFF, db=DB):
    return one(
        db,
        f"""select count(*) filter(where channel='Browser') as browser,
            count(*) filter(where channel='Telephone') as telephone
            from calls where {ACTIVE}""",
        **limits(),
    )


@router.get("/insights")
def insights(days: int = Query(default=7, ge=1, le=30), u=STAFF, db=DB):
    start = now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=days - 1
    )
    totals = one(
        db,
        f"""with closed as (select outcome,escalated,
          (select count(*) from appointments a where a.call_id=calls.id) as bookings from calls
        where started>=:start and not ({ACTIVE}))
        select count(*) as closed,
        count(*) filter(where bookings>0 or outcome='Booked') as booked,
        coalesce(sum(bookings),0)::int as appointments,
        count(*) filter(where bookings>0 or outcome in ('Booked','Rescheduled','Cancelled','Message recorded')) as completed,
        count(*) filter(where outcome in ('Expired','In progress')) as expired,
        count(*) filter(where outcome='Change declined') as declined,
        count(*) filter(where escalated) as escalated from closed""",
        start=start,
        **limits(),
    )
    timing = one(
        db,
        """with replies as (
        select cast(turn->>'processing_ms' as integer) as processing,
        cast(turn->>'audio_ms' as integer) as audio
        from calls cross join lateral jsonb_array_elements(transcript) turn
        where started>=:start and turn->>'role'='AI')
        select count(processing) as samples,round(avg(processing)) as mean_ms,
        percentile_disc(.95) within group(order by processing) as p95_ms,
        count(audio) as audio_samples,round(avg(audio)) as audio_ms,
        percentile_disc(.95) within group(order by audio) as p95_audio_ms from replies""",
        start=start,
    )
    topics = rows(
        db,
        """select turn->>'intent' as topic,count(*) as n
        from calls cross join lateral jsonb_array_elements(transcript) turn
        where started>=:start and turn->>'role'='Caller'
        and turn->>'intent' in ('clinic_timings','sunday_hours','location_information',
        'doctor_availability','consultation_fees','service_information','doctor_information',
        'clinic_overview','walk_in','parking','contact_information','book_appointment',
        'cancel_appointment','reschedule_appointment','human_assistance')
        group by 1 order by 2 desc,1 limit 6""",
        start=start,
    )
    return {"days": days, "since": start.date(), **totals, **timing, "topics": topics}
