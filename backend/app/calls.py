import hmac
import json
import secrets
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .auth import DB, STAFF, check_rate, current
from .concierge import public_question
from .conversation import finish, finish_social, interpret, prepare_browser_language
from .database import audit, now, one, rows, settings
from .dialogue import GREETING, respond
from .language import urdu_reply
from .records import phone
from .safety import emergency

BROWSER_IDLE_SECONDS = 1800
PHONE_IDLE_SECONDS = 600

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
def history(summary: bool = False, u=STAFF, db=DB):
    if summary:
        return rows(
            db,
            """select id,started,channel,outcome,escalated,
        (select count(*) from appointments a where a.call_id=calls.id) as bookings,
        extract(epoch from (updated-started))::int seconds from calls order by started desc""",
        )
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
    if u["channel"] == "Browser" and settings.groq_replies:
        prepare_browser_language()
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
    return {
        "id": cid,
        "reply": GREETING,
        "turn": 1,
        **({"llm_routing": True} if u.get("deepgram") else {}),
    }


def phone_dialogue(call):
    """Offer Deepgram control of wording only for conversational turns."""
    if call["outcome"] != "In progress" or call.get("facts"):
        return None
    if call.get("intent") == "booking_completed":
        return None
    topic = call.get("casual") or call.get("goal")
    if topic in {"chat", "ask_name", "ask_phone", "ask_age"}:
        return {"topic": topic, "resume": None}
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
    route: str | None = Field(default=None, max_length=40)
    incoming_number: str | None = Field(default=None, max_length=20, repr=False)
    hands_free: bool = False
    language: Literal["en-PK", "ur-PK", "mixed"] = "en-PK"
    previous_audio_ms: int | None = Field(default=None, ge=0, le=300000)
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
    _renew(request, response, data["id"])
    return data


def _renew(request, response, cid):
    response.set_cookie(
        "clinic_call",
        _proof(cid),
        max_age=3600,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path=f"/api/calls/browser/{cid}",
    )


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
    else:
        _renew(request, response, cid)
    return {k: result[k] for k in ("id", "turn", "reply", "done")}


@router.post("/{cid}")
def talk(cid: UUID, data: Turn, u=ACTOR, db=DB):
    started = perf_counter()
    # Fetch only the context used for the next turn. Keep the full audit trail in PostgreSQL.
    call = one(
        db,
        """select id,owner_id,channel,updated,state,outcome,escalated,message,
        jsonb_array_length(transcript) as version,
        jsonb_build_array(transcript -> -2, transcript -> -1) as transcript
        from calls where id=:id for update""",
        id=cid,
    )
    if not call or call["owner_id"] != u["id"] or call["channel"] != u["channel"]:
        raise HTTPException(404)
    transcript = call["transcript"]
    if transcript[0] is None:
        transcript.pop(0)
    if call["version"] != data.turn or call["outcome"] != "In progress":
        raise HTTPException(409, "Call already changed. Check its transcript.")
    # The trusted telephone worker returns generated wording with the next turn
    # (including hangup). It can only annotate the last conversational reply.
    if u.get("deepgram") and data.previous_wording and transcript[-1].get("composable"):
        transcript[-1].update(text=data.previous_wording, source="Deepgram")
    if u.get("deepgram") and data.previous_audio_ms is not None and data.turn > 1:
        transcript[-1]["audio_ms"] = data.previous_audio_ms
    # Caller ID is a suggested contact only. Don't persist it as call metadata,
    # authorize changes with it, or accept caller ID from a browser.
    if u["channel"] == "Telephone" and data.incoming_number:
        try:
            call["incoming_phone"] = phone(data.incoming_number)
        except ValueError:
            pass
    if u.get("deepgram"):
        call["route"] = data.route
    call["hands_free"] = data.hands_free
    idle_limit = (
        BROWSER_IDLE_SECONDS if call["channel"] == "Browser" else PHONE_IDLE_SECONDS
    )
    expired = (now() - call["updated"]).total_seconds() > idle_limit
    if expired and not emergency(data.text):
        call["outcome"] = "Expired"
        reply = "This session expired. Please start a new call."
    else:
        if (
            settings.groq_replies
            and call["channel"] == "Browser"
            and (data.hands_free or u.get("limit_key"))
            and data.language == "en-PK"
            and not emergency(data.text)
        ):
            prior = transcript[-2].get("intent") if len(transcript) > 1 else None
            query = public_question(data.text, call["state"], prior)
            if query:
                # Never wait on a network request while holding a call's row lock.
                # The final version check rolls back stale or duplicate turns.
                db.rollback()
                call["plan"] = interpret(query)
        reply = respond(db, call, data.text.strip())
    done = call["outcome"] != "In progress"
    source = "Groq" if call.get("composed") else "Local"
    if (
        call.get("social")
        and not done
        and call["channel"] == "Browser"
        and data.language == "en-PK"
    ):
        # Groq sees only a predefined topic, never the utterance or draft.
        db.rollback()
        prior = transcript[-2].get("intent") if len(transcript) >= 2 else None
        reply, source = finish_social(call["social"], prior, reply)
    # The Deepgram session already has its own managed language model.
    elif (
        call.get("goal")
        and not done
        and not u.get("deepgram")
        and not data.hands_free
        and "plan" not in call
        and data.language == "en-PK"
    ):
        # Only read-only turns request wording. Release the row lock before
        # network I/O. The conditional update below rejects a competing turn.
        db.rollback()
        reply, source = finish(call, reply)
    guidance = phone_dialogue(call) if u.get("deepgram") else None
    if data.language == "ur-PK" and call["channel"] == "Browser":
        reply = urdu_reply(call, reply)
    # Rephrase a stuck step without replaying an action or inventing a new slot.
    if (
        not done
        and reply == transcript[-1].get("text")
        and call.get("intent") != "repeat"
        and data.language != "ur-PK"
        and not call.get("facts")
    ):
        alternative = {
            "name": "What name should I put on the booking?",
            "phone": "Please say the mobile number one digit at a time, starting with zero three.",
            "slot": "You can say first or second, or ask for another day.",
            "dob": "Please say the day, the month in words, then the four-digit year.",
            "concern": "What brings you in?",
            "date": "Try a weekday and a time of day, or say next available.",
        }.get(call["state"].get("step"))
        if call.get("intent") in {"other", "clarify", "identity"}:
            alternative = (
                "Would you like directions, clinic hours, or help with an appointment?"
            )
        if alternative and (
            call.get("goal") in {"concern", "date", "clarify", "other"}
            or reply.startswith(("Please ", "I'm a virtual"))
        ):
            reply, source, guidance = alternative, "Local", None
    routing = {"intent": call.get("intent"), "prediction": call.get("prediction")}
    # Learning loop: unclear turns become ML review items in the lab, so
    # real phrasings that confused the model can become training examples
    # after staff review. Digits/personal turns are never stored here.
    prediction = call.get("prediction") or {}
    if (
        prediction.get("low")
        and not call.get("phone_input")
        and not any(ch.isdigit() for ch in data.text)
        and len(data.text) <= 280
    ):
        try:
            with db.begin_nested():
                one(
                    db,
                    "insert into predictions(utterance,intent,confidence,model) "
                    "values(:t,:intent,:confidence,:model) returning id",
                    t=data.text,
                    intent=prediction.get("intent") or "other",
                    confidence=prediction.get("confidence") or 0,
                    model=prediction.get("model") or "unknown",
                )
        except Exception:
            pass  # Review logging must never break a live call.
    if call.get("plan"):
        routing["language_route"] = call["plan"][0]
    caller_text = "[Mobile number input]" if call.get("phone_input") else data.text
    logged_reply = call.get("readback", reply)
    transcript.extend(
        [
            {"role": "Caller", "text": caller_text, **routing},
            {
                "role": "AI",
                "text": logged_reply,
                "source": source,
                "processing_ms": round((perf_counter() - started) * 1000),
                "goal": call.get("goal"),
                **(
                    {
                        "confirm_prompt": (
                            "Please confirm." in reply
                            or reply.startswith("Please say yes to confirm")
                        )
                        or (
                            data.language == "ur-PK"
                            and call["state"].get("step") == "confirm"
                            and "درست" in reply
                        )
                    }
                    if call["state"].get("step") == "confirm"
                    else {}
                ),
                **({"composable": True} if guidance else {}),
                **({"check_audio": True} if call.get("check_audio") else {}),
                **({"caller_prompt": True} if call.get("caller_prompt") else {}),
            },
        ]
    )
    updated = one(
        db,
        """update calls set transcript=(transcript - (-1)) || cast(:t as jsonb),state=:s,outcome=:o,escalated=:e,message=:m,updated=clock_timestamp()
        where id=:c and outcome='In progress' and jsonb_array_length(transcript)=:expected returning id""",
        expected=data.turn,
        c=cid,
        t=json.dumps(transcript[-3:]),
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
        "turn": data.turn + 2,
        "done": done,
        "outcome": call["outcome"],
        **(
            {"llm_routing": True, "step": call["state"].get("step")}
            if u.get("deepgram")
            else {}
        ),
        "awaiting_confirmation": not done and call["state"].get("step") == "confirm",
        **({"dialogue": guidance} if guidance else {}),
    }
