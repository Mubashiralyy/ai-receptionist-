"""Fictional family bookings, only through medicare_test."""

from datetime import timedelta

import pytest

from backend.app.database import Session, engine, now, one, rows, settings
from backend.app.spoken import age_years, phone_entry, spoken_choice


def start(client):
    assert engine.url.database == "medicare_test"
    headers = {"x-voice-key": settings.voice_secret, "x-phone-provider": "deepgram"}
    data = client.post("/api/calls", headers=headers).json()
    assert (
        "MediCare Multispecialty Clinic" in data["reply"]
        and "transcript" not in data["reply"]
    )

    def say(text, route="continue"):
        result = client.post(
            "/api/calls/" + data["id"],
            headers=headers,
            json={"text": text, "turn": data["turn"], "route": route},
        )
        assert result.status_code == 200
        data.update(result.json())
        return result.json()["reply"]

    return data, say


def future(weeks):
    day = now().date() + timedelta(weeks=weeks)
    return (day - timedelta(days=day.weekday())).isoformat()


def visits(data):
    with Session() as db:
        return rows(
            db,
            """select a.id,a.voice_reference,a.starts,a.status,p.name,p.phone,p.reported_age,p.dob
          from appointments a join patients p on p.id=a.patient_id where call_id=:c order by a.id""",
            c=data["id"],
        )


def test_progressive_mobile_age_and_second_booking(client):
    state, say = start(client)
    assert "openings" in say("I need a dentist on " + future(16), "doctor_availability")
    assert "patient's name" in say("First please")
    assert "mobile" in say("Sara Example")
    say("three four five")
    say("oh sorry zero three four five")
    assert "Crescent Lane" in say("Where is the clinic?", "location_information")
    say("double one two")
    assert "old" in say("three four five six")
    assert "years" in say("5 January 1999")
    review = say("I'm twenty-eight years old")
    assert "age 28" in review and "0 3 4 5, 1 1 2, 3 4 5 6" in review
    changed = say("Sorry the last two digits should be seven eight")
    assert "3 4 7 8" in changed
    assert not visits(state)
    assert "Booked." in say("yes")
    assert not state["done"] and "another" not in state["reply"].lower()
    assert "reason" in say(
        "I would like another appointment for my sister", "book_appointment"
    )
    assert "openings" in say("toothache " + future(16))
    assert "patient's name" in say("first")
    say("Nadia Example")
    assert "old" in say("Use the same phone number")
    assert "age 14" in say("fourteen")
    assert "Booked." in say("yes")
    booked = visits(state)
    assert len(booked) == 2 and booked[0]["starts"] != booked[1]["starts"]
    assert [v["name"] for v in booked] == ["Sara Example", "Nadia Example"]
    assert all(v["dob"] is None and v["phone"] == "+923451123478" for v in booked)
    assert len({v["voice_reference"] for v in booked}) == 2
    say("no thanks")
    assert state["done"] and state["outcome"] == "Booked"
    with Session() as db:
        call = one(db, "select state,transcript from calls where id=:c", c=state["id"])
        assert call["state"] == {} and "0 3 4 5" not in str(call["transcript"])
    # Age-only records use a random reference, registered mobile and full name.
    _, again = start(client)
    again("please cancel my appointment", "cancel_appointment")
    again(str(booked[0]["voice_reference"]))
    assert "full name" in again("03451123478")
    assert "verify" in again("Someone Else")
    assert visits(state)[0]["status"] == "Booked"
    _, again = start(client)
    again("please cancel my appointment", "cancel_appointment")
    again(str(booked[0]["voice_reference"]))
    again("0345")
    again("1123478")
    assert "confirm" in again("Sara Example")
    assert "Cancelled" in again("yes")
    assert [v["status"] for v in visits(state)] == ["Cancelled", "Booked"]


def test_three_separate_appointments_only_when_requested(client):
    state, say = start(client)
    first = say(
        "Can I book three appointments for my children on " + future(17),
        "book_appointment",
    )
    assert "first child" in first
    for i, (name, age) in enumerate(
        [("Ali Example", 6), ("Hina Example", 9), ("Sara Example", 13)]
    ):
        assert "openings" in say("a toothache")
        say("first")
        say(name)
        assert "old" in say(
            "zero three double zero one two three four five six seven"
            if not i
            else "same number"
        )
        recap = say(str(age))
        assert name in recap and f"age {age}" in recap
        assert len(visits(state)) == i
        booked = say("yes")
        assert "Booked." in booked
        assert len(visits(state)) == i + 1
        assert not state["done"]
    assert len({v["starts"] for v in visits(state)}) == 3
    assert "another" not in booked.lower()
    say("end call")
    assert state["outcome"] == "Booked"


def test_second_request_can_stop_and_first_remains(client):
    state, say = start(client)
    assert "first child" in say(
        "book appointments for my two children", "book_appointment"
    )
    say("checkup on " + future(18))
    say("first")
    say("Noor Example")
    say("0345 111 2233")
    say("twelve")
    assert "second child" in say("yes")
    say("I have chest pain")
    assert state["outcome"] == "Emergency advice" and len(visits(state)) == 1


def test_name_and_specialty_and_interruption(client):
    state, say = start(client)
    assert "can't find" in say("Is Dr Nonexistent available?", "doctor_availability")
    assert "openings" in say(
        "I have tooth pain. Do you have a dentist available?", "doctor_availability"
    )
    assert "Dentistry" in state["reply"]
    say("first")
    assert "Dr Ayesha Malik" in say(
        "Is Dr Malik available tomorrow?", "doctor_availability"
    )
    assert state["step"] == "name"
    assert "mobile" in say("Hana Example")
    say("end call")
    _, say = start(client)
    assert "General Medicine" in say(
        "I have a headache, is a doctor available?", "doctor_availability"
    )


def test_llm_can_route_without_generating_any_values(client, monkeypatch):
    def fail(*args):
        raise AssertionError(
            "A clear LLM route should not need the fallback classifier"
        )

    from backend.app import intent

    monkeypatch.setattr(intent, "predict", fail)
    state, say = start(client)
    say("How's your day going so far?", "chat")
    assert state["dialogue"]["topic"] == "chat"
    assert "reason" in say("I'd love to schedule an appointment", "book_appointment")
    assert "emergency" in say("I have chest pain", "chat").lower()
    assert not visits(state)


@pytest.mark.parametrize(
    "phrase",
    [
        "9:30",
        "nine thirty AM",
        "9:30 a.m.",
        "half past nine",
        "I'd like to book the appointment at nine thirty",
        "first",
        "the first one",
    ],
)
def test_match_spoken_slots(phrase):
    choices = ["2027-03-08T09:30:00+05:00", "2027-03-08T10:00:00+05:00"]
    assert spoken_choice(phrase, choices) == choices[0]
    assert spoken_choice("nine AM", choices) is None
    assert spoken_choice("9:30", choices + ["2027-03-08T21:30:00+05:00"]) is None


def test_partial_mobile_and_corrections():
    s = {}
    for phrase in ("zero three", "triple four", "two five", "one"):
        assert phone_entry(s, phrase)
    assert phone_entry(s, "zero one two") is None
    assert s["phone"] == "+923444251012"
    assert phone_entry(s, "change last digit to five") is None and s["phone"].endswith(
        "5"
    )
    for phrase in ("-2", "two hundred", "2024-03-02", "121", "I am not sure"):
        assert age_years(phrase) is None
    assert age_years("thirty five years old") == 35


def test_correct_time_and_number_without_repeating_patient(client):
    state, say = start(client)
    assert "openings" in say(
        "My name is Nora Example and I want to book a dental appointment on "
        + future(21),
        "book_appointment",
    )
    assert "mobile" in say("first")
    say("0345")
    say("123")
    assert "old" in say("4567")
    first = say("29")
    assert "Nora Example" in first
    assert "change" in say("no")
    assert "Please confirm" in say("change my number to 03451239876")
    assert "day" in say("another day")
    assert "openings" in say(future(22))
    revised = say("second")
    assert "Nora Example" in revised and "age 29" in revised and "9 8 7 6" in revised
    assert "Crescent Lane" in say("Where is the clinic?")
    assert "Please confirm" in say("yes")
    assert not visits(state)
    assert "Booked" in say("yes")
    say("end call")
    assert len(visits(state)) == 1


def test_ages_in_portal_and_booking_count(client):
    patient = client.post(
        "/api/records/patients",
        json={"name": "Age Example", "reported_age": 12, "phone": "03331234567"},
    )
    assert (
        patient.status_code == 200
        and patient.json()["dob"] is None
        and patient.json()["age_on"]
    )
    assert (
        client.post(
            "/api/records/patients",
            json={"name": "Missing Age", "phone": "03331234567"},
        ).status_code
        == 422
    )
    before = client.get("/api/insights").json()
    state, say = start(client)
    say("I want to book two dental appointments on " + future(23), "book_appointment")
    for name in ("Sara Family", "Nora Family"):
        say("first")
        say(name)
        say("03335555666")
        say("23")
        assert "Booked" in say("yes")
    say("end call")
    after = client.get("/api/insights").json()
    assert after["booked"] == before["booked"] + 1
    assert after["appointments"] == before["appointments"] + 2
    assert len(visits(state)) == 2


def test_family_pronouns_and_corrections_across_pauses(client):
    state, say = start(client)
    assert "first child" in say(
        "Please book visits for both of my kids on " + future(24), "book_appointment"
    )
    assert "Dentistry" in say("My son has tooth pain")
    say("first")
    assert "mobile" in say("His name is Ali Family")
    say("0345")
    say("oh sorry")
    say("0300")
    assert "old" in say("2223344")
    check = say("My son is eight")
    assert "Ali Family, age 8" in check and "His Name" not in check
    assert "replacement" in say("Change the last two digits")
    assert "0 3 0 0, 2 2 2, 3 3 7 9" in say("seven nine")
    assert "second child" in say("yes")
    first = visits(state)[0]
    assert first["name"] == "Ali Family" and first["phone"] == "+923002223379"
    assert str(first["voice_reference"]) in say("Can you repeat the booking reference?")
    assert state["step"] == "concern"
    assert "Dentistry" in say("my daughter needs a dentist")
    say("first")
    assert "mobile" in say("My daughter's name is Amy Family")
    assert "old" in say("same number")
    assert "Amy Family, age 6" in say("She's six")
    say("yes")
    assert len(visits(state)) == 2
    say("one more question", "continue")
    assert state["step"] != "concern"
    say("end call")


def test_only_queue_explicit_extra_visits():
    from backend.app.visit_flow import MORE, requested_visits

    assert not MORE.search("one more thing")
    assert not MORE.search("one more question")
    assert MORE.search("one more please")
    assert MORE.search("another appointment")
    assert requested_visits("please book two visits for my kids") == 2
    assert not requested_visits("how much do two appointments cost")
    assert not requested_visits("cancel my three appointments")


@pytest.mark.parametrize("step", ["slot", "name", "phone", "age", "confirm"])
def test_refuse_or_ask_staff_overrides_expected_field(client, step):
    for request in ("Please connect me to a real person", "I do not want to book"):
        state, say = start(client)
        say("I need a dentist on " + future(25), "doctor_availability")
        for current, value in [
            ("slot", "first"),
            ("name", "Jamie Example"),
            ("phone", "03450011223"),
            ("age", "31"),
        ]:
            if current == step:
                break
            say(value)
        assert state["step"] == step
        response = say(request, "continue")
        if request.startswith("Please"):
            assert state["step"] == "message" and "transfer you live" in response
            assert "emergency" in say("I have chest pain").lower()
        else:
            assert not state["step"] and "won't book" in response
            say("end call")
        assert not visits(state)


def test_phone_picks_up_the_interrupted_draft(client):
    state, say = start(client)
    say("I need a dentist on " + future(26), "doctor_availability")
    say("first")
    say("Casey Example")
    say("0345")
    assert "Crescent Lane" in say("Where is the clinic?", "location_information")
    assert state["step"] == "phone"
    say("How's your day?", "chat")
    assert state["dialogue"]["topic"] == "chat"
    assert "4 digits" in say("Let's go back to my appointment", "book_appointment")
    assert "old" in say("4445566")
    say("What are your hours?", "clinic_timings")
    assert "old" in say("Okay, book my appointment again", "book_appointment")
    check = say("29")
    assert "Casey Example" in check and "4 4 4, 5 5 6 6" in check
    say("where are you?", "location_information")
    assert "Please confirm" in say("Go ahead and book it", "book_appointment")
    assert not visits(state)
    assert "Booked." in say("yes")
    say("goodbye")
    assert len(visits(state)) == 1


@pytest.mark.parametrize(
    "phrase",
    [
        "it's 0 3 before 4 5",
        "zero three in front of four five",
        "before 45 add 03",
        "you missed zero three",
        "03",
        "zero three before forty five",
    ],
)
def test_insert_missing_prefix_without_losing_trailing_digits(phrase):
    s = {}
    assert "4 5" in phone_entry(s, "45 123")
    assert phone_entry(s, phrase)
    assert s["phone_buffer"] == "0345123"
    assert phone_entry(s, "4567") is None
    assert s["phone"] == "+923451234567"


def test_prefix_anchor_must_match_and_retry_is_idempotent():
    s = {"phone_buffer": "45123"}
    assert "match" in phone_entry(s, "zero three before four six")
    assert s["phone_buffer"] == "45123"
    for _ in range(2):
        phone_entry(s, "it's zero three before four five")
        assert s["phone_buffer"] == "0345123"


def test_general_openings_single_name_and_missing_prefix_with_asides(client):
    state, say = start(client)
    assert "reason" in say("I want to book an appointment", "book_appointment")
    assert "General Medicine" in say("general checkup")
    slots = say(future(27))
    assert "Mariam Iqbal" in slots and "Ayesha Malik" in slots
    assert "name" in say("the second one")
    assert "name" in say("just movies") and state["step"] == "name"
    assert "mobile" in say("Ali")
    assert "4 5" in say("four five")
    assert "Crescent Lane" in say("Where is the clinic?", "location_information")
    assert "0 3 4 5" in say("It's 0 3 before 4 5.")
    assert "experience" in say(
        "Explain, I want to know about qualification", "doctor_information"
    )
    assert "4 digits" in say("let's go back to my appointment", "book_appointment")
    assert "old" in say("112 3456")
    check = say("27")
    assert (
        "Ali, age 27" in check
        and "Mariam Iqbal" in check
        and "0 3 4 5, 1 1 2, 3 4 5 6" in check
    )
    assert not visits(state)
    assert "Booked." in say("yes")
    say("end call")
    with Session() as db:
        row = one(
            db,
            """select d.name, c.transcript from calls c join appointments a on a.call_id=c.id
                    join doctors d on d.id=a.doctor_id where c.id=:c""",
            c=state["id"],
        )
        assert row["name"] == "Mariam Iqbal"
        assert "0 3 4 5" not in str(row["transcript"])
        assert "before 4 5" not in str(row["transcript"])


def test_same_day_and_later_times_are_not_a_handoff(client):
    state, say = start(client)
    say("I want to book a general checkup", "book_appointment")
    first = say("Monday")
    assert "Mariam" in first
    assert "Which time" in say("Monday works for me")
    later = say("none good")
    assert later != first and "Mariam" in later
    assert "name" in say("Dr Mariam")
    assert state["step"] == "name"
    assert not visits(state)


def test_partial_prefix_can_itself_be_split_and_full_suffix_is_retained():
    s = {}
    phone_entry(s, "45 123 4567")
    phone_entry(s, "zero")
    assert phone_entry(s, "three") is None
    assert s["phone"] == "+923451234567"


def test_two_doctors_at_another_time_keep_requested_time(client):
    state, say = start(client)
    say("I want to book a general checkup", "book_appointment")
    say(future(29))
    both = say("Could I come at 11:30?")
    assert "11:30" in both and "Mariam" in both and "Ayesha" in both
    assert "name" in say("second")
    say("Hana")
    say("0345")
    say("Can I come before 4?")
    assert "4 digits" in say("let's go back to my appointment", "book_appointment")
    say("7891234")
    review = say("31")
    assert "11:30 AM" in review and "Mariam Iqbal" in review
    assert not visits(state)


def test_only_requested_clinician_offered(client):
    state, say = start(client)
    reply = say("Is Dr Mariam available on " + future(30), "doctor_availability")
    assert "Mariam Iqbal" in reply and "Ayesha" not in reply
    assert "name" in say("first")
    assert "mobile" in say("Just Zain")
    say("45 123 4567")
    assert "old" in say("zero three before four five")
    recap = say("38")
    assert "Zain, age 38" in recap and "Mariam" in recap
    assert not visits(state)
