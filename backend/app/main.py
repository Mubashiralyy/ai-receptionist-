from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, OperationalError

from ml.inference import metrics, predict
from ml.laboratory import evaluation

from . import auth, booking, calls, clinic, demand, records, reports
from .auth import ADMIN, DB, STAFF
from .database import audit, one, rows

app = FastAPI(title="MediCare Multispecialty Clinic", version="1.0")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
for module in [auth, booking, records, calls, clinic, demand, reports]:
    app.include_router(module.router)


@app.middleware("http")
async def csrf(request: Request, call_next):
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and request.headers.get("x-clinic") != "1"
    ):
        return JSONResponse({"detail": "Missing clinic request header."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    error = exc.errors()[0]
    return JSONResponse({"detail": f"{error['loc'][-1]} · {error['msg']}"}, 422)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse(
        {
            "detail": "Duplicate record, invalid reference or unavailable slot. Refresh and check your entries."
        },
        409,
    )


@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    return JSONResponse(
        {
            "detail": "Database temporarily unavailable. Check the record before retrying."
        },
        503,
    )


@app.get("/api/health")
def health(db=DB):
    status = one(
        db, "select current_timestamp as time, current_schema()='medicare' as ready"
    )
    return {**status, "intent_model": metrics()["version"]}


@app.get("/api/audit")
def recent(u=ADMIN, db=DB):
    return rows(db, "select * from audit order by id desc limit 500")


class Phrase(BaseModel):
    text: str = Field(min_length=1, max_length=600)


def lab_results():
    try:
        return evaluation()
    except (ValueError, OSError, KeyError):
        raise HTTPException(
            503,
            "Cannot verify the active model and labeled dataset. Check the local training files.",
        ) from None


@app.get("/api/lab/dataset")
def lab_dataset(u=STAFF):
    report, examples = lab_results()
    return {"version": report["version"], "examples": examples}


@app.get("/api/lab")
def lab(u=STAFF, db=DB):
    report, _ = lab_results()
    return {
        **report,
        "usage": one(
            db,
            """select count(*) as predictions,
                       count(*) filter (where reviewed) as reviewed
                       from predictions where model=:version""",
            version=report["version"],
        ),
        "history": rows(db, "select * from predictions order by id desc limit 200"),
    }


@app.post("/api/lab")
def classify(data: Phrase, u=STAFF, db=DB):
    result = predict(data.text)
    row = one(
        db,
        "insert into predictions(utterance,intent,confidence,model) values(:t,:intent,:confidence,:model) returning id",
        t=data.text,
        **result,
    )
    db.commit()
    return {**row, **result}


@app.patch("/api/lab/{pid}")
def review(pid: int, label: str, approve: bool = False, u=STAFF, db=DB):
    if label not in metrics()["labels"]:
        raise HTTPException(422, "Invalid intent.")
    if approve and u["role"] != "Administrator":
        raise HTTPException(403)
    result = one(
        db,
        """update predictions set correction=:l,reviewed=:v where id=:id
        and not reviewed and (not :v or correction=:l) returning *""",
        l=label,
        v=approve,
        id=pid,
    )
    if not result:
        raise HTTPException(409, "Correction unavailable or already reviewed.")
    audit(
        db,
        u["username"],
        ("Reviewed" if approve else "Suggested") + f" correction #{pid}",
    )
    db.commit()
    return result
