import hmac
import json
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .auth import DB, STAFF, check_rate, current
from .conversation import finish
from .database import audit, now, one, rows, settings
from .dialogue import GREETING, respond
from .safety import emergency

router = APIRouter(prefix="/api/calls")


def actor(request: Request, db=DB):
    key = request.headers.get("x-voice-key")
    if key and secrets.compare_digest(key.encode(), settings.voice_secret.encode()):
        return {
            "id": None,
            "username": "SIP worker",
            "channel": "Telephone",
            "deepgram": request.headers.get("x-phone-provider") == "deepgram",
        }
    user = current(request, db)
    if user["role"] == "Doctor":
        raise HTTPException(403)
    return {**user, "channel": "Browser"}


ACTOR = Depends(actor)


@router.get("")
def history(u=STAFF, db=DB):
    return rows(
        db,
        """select id,started,updated,channel,outcome,transcript,message,escalated,resolved,
        extract(epoch from (updated-started))::int seconds from calls order by started desc""",
    )


@router.patch("/{cid}/resolve")
def resolve(cid: UUID, u=STAFF, db=DB):
    if not one(
        db,
        "update calls set resolved=true where id=:c and escalated and not resolved returning id",
        c=cid,
    ):
        raise HTTPException(409, "Item already reviewed or unavailable.")
    audit(db, u["username"], f"Reviewed escalation {cid}")
    db.commit()
    return {"ok": True}


@router.post("")
def start(u=ACTOR, db=DB):
    check_rate(("calls", u["channel"], u.get("limit_key", u["id"])), 30)
    cid = uuid4()
    one(
        db,
        "insert into calls(id,channel,owner_id,transcript) values(:id,:c,:o,:t) returning id",
        id=cid,
        c=u["channel"],
        o=u["id"],
        t=json.dumps([{"role": "AI", "text": GREETING}]),
    )
    db.commit()
    return {"id": cid, "reply": GREETING, "turn": 1}


def phone_dialogue(call):
    """Offer Deepgram control of wording only for conversational turns."""
    if call["outcome"] != "In progress" or call.get("facts"):
        return None
    topic = call.get("casual") or call.get("goal")
    if topic not in {
        "wellbeing",
        "greeting",
        "connection",
        "thanks",
        "other",
        "clarify",
        "concern",
        "date",
    }:
        return None
    step = call["state"].get("step")
    if step not in {None, "date", "slot", "concern"}:
        return None
    if call.get("check_audio"):
        step = "check_audio"
    return {"topic": topic, "resume": step}


class Turn(BaseModel):
    text: str = Field(min_length=1, max_length=600, pattern=r"\S")
    turn: int = Field(ge=1)
    previous_wording: str | None = Field(default=None, max_length=360)


# These endpoints can continue only the single browser call started by this
# visitor. They grant no staff access, transcript search or telephone credentials.
def _proof(cid):
    return hmac.digest(
        settings.jwt_secret.encode(), b"browser-call:" + cid.bytes, "sha256"
    ).hex()


def _visitor(request):
    return {
        "id": None,
        "username": "Browser caller",
        "channel": "Browser",
        "limit_key": request.client.host if request.client else "guest",
    }


@router.post("/browser/start")
def browser_start(request: Request, response: Response, db=DB):
    visitor = _visitor(request)
    check_rate(("browser-start", visitor["limit_key"]), 10)
    data = start(visitor, db)
    cid = data["id"]
    response.set_cookie(
        "clinic_call",
        _proof(cid),
        max_age=3600,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path=f"/api/calls/browser/{cid}",
    )
    return data


@router.post("/browser/{cid}")
def browser_turn(cid: UUID, data: Turn, request: Request, response: Response, db=DB):
    if not secrets.compare_digest(
        request.cookies.get("clinic_call", "").encode(), _proof(cid).encode()
    ):
        raise HTTPException(404)
    visitor = _visitor(request)
    check_rate(("browser-turn", visitor["limit_key"]), 60)
    result = talk(cid, data, visitor, db)
    if result["done"]:
        response.delete_cookie("clinic_call", path=f"/api/calls/browser/{cid}")
    return {k: result[k] for k in ("id", "turn", "reply", "done")}


@router.post("/{cid}")
def talk(cid: UUID, data: Turn, u=ACTOR, db=DB):
    call = one(db, "select * from calls where id=:id for update", id=cid)
    if not call or call["owner_id"] != u["id"] or call["channel"] != u["channel"]:
        raise HTTPException(404)
    transcript = call["transcript"]
    if len(transcript) != data.turn or call["outcome"] != "In progress":
        raise HTTPException(409, "Call already changed. Check its transcript.")
    # The trusted telephone worker returns generated wording with the next turn
    # (including hangup). It can only annotate the last conversational reply.
    if u.get("deepgram") and data.previous_wording and transcript[-1].get("composable"):
        transcript[-1].update(text=data.previous_wording, source="Deepgram")
    expired = (now() - call["updated"]).total_seconds() > 600 or data.turn > 99
    if expired and not emergency(data.text):
        call["outcome"] = "Expired"
        reply = "This session expired. Please start a new call."
    else:
        reply = respond(db, call, data.text.strip())
    done = call["outcome"] != "In progress"
    source = "Local"
    # The Deepgram session already has its own managed language model.
    if call.get("goal") and not done and not u.get("deepgram"):
        # Only read-only turns request wording. Release the row lock before
        # network I/O. The conditional update below rejects a competing turn.
        db.rollback()
        reply, source = finish(call, reply)
    guidance = phone_dialogue(call) if u.get("deepgram") else None
    routing = {"intent": call.get("intent"), "prediction": call.get("prediction")}
    transcript.extend(
        [
            {"role": "Caller", "text": data.text, **routing},
            {
                "role": "AI",
                "text": reply,
                "source": source,
                "goal": call.get("goal"),
                **({"composable": True} if guidance else {}),
                **({"check_audio": True} if call.get("check_audio") else {}),
            },
        ]
    )
    updated = one(
        db,
        """update calls set transcript=:t,state=:s,outcome=:o,escalated=:e,message=:m,updated=clock_timestamp()
        where id=:c and outcome='In progress' and jsonb_array_length(transcript)=:expected returning id""",
        expected=data.turn,
        c=cid,
        t=json.dumps(transcript),
        s=json.dumps({} if done else call["state"]),
        o=call["outcome"],
        m=call["message"],
        e=call["escalated"],
    )
    if not updated:
        raise HTTPException(409, "Call already changed. Check its transcript.")
    if done:
        audit(db, u["username"], f"{call['channel']} call · {call['outcome']}")
    db.commit()
    return {
        "reply": reply,
        "source": source,
        **routing,
        "id": cid,
        "turn": len(transcript),
        "done": done,
        "outcome": call["outcome"],
        "awaiting_confirmation": not done and call["state"].get("step") == "confirm",
        **({"dialogue": guidance} if guidance else {}),
    }
