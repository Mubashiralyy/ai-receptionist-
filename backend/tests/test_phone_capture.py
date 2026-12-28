"""Phone-number capture on a call: partial digits, read-back, corrections."""

from backend.app.dialogue import continue_step, digits


def call(step="phone", **state):
    return {"state": {"step": step, "action": "book", **state}}


def test_digits_understands_roman_urdu_and_double():
    assert digits("sifar teen double saat") == "0377"
    assert digits("oh three hundred") == "03"
    assert digits("zero three zero zero") == "0300"


def test_partial_number_continues_across_turns():
    c = call(name="Rana Example")
    reply = continue_step(None, c, "zero three zero zero")
    assert "4 digits so far" in reply
    reply = continue_step(None, c, "one two three")
    assert "7 digits so far" in reply
    reply = continue_step(None, c, "four five six seven")
    assert reply.startswith("I heard 0 3 0 0, 1 2 3, 4 5 6 7.")
    assert c["state"]["step"] == "phone_confirm"
    assert c["state"]["name"] == "Rana Example"
    assert "date of birth" in continue_step(None, c, "yes")
    assert c["state"]["phone"] == "+923001234567"


def test_last_digit_correction_without_restart():
    c = call(step="phone_confirm", phone="+923001234567", name="Rana Example")
    reply = continue_step(None, c, "nahi akhri digit paanch hai")
    assert reply.startswith("I heard 0 3 0 0, 1 2 3, 4 5 6 5.")
    assert c["state"]["step"] == "phone_confirm"
    assert c["state"]["name"] == "Rana Example"


def test_wrong_number_reasks_and_keeps_booking():
    c = call(
        step="phone_confirm",
        phone="+923001234567",
        name="Rana Example",
        starts="2027-01-05T10:00:00+05:00",
    )
    reply = continue_step(None, c, "no that is wrong")
    assert "full mobile number again" in reply
    assert c["state"]["step"] == "phone"
    assert c["state"]["name"] == "Rana Example"
    assert c["state"]["starts"] == "2027-01-05T10:00:00+05:00"
    reply = continue_step(None, c, "0300 999 8888")
    assert reply.startswith("I heard 0 3 0 0, 9 9 9, 8 8 8 8.")


def test_unclear_number_gets_guidance_not_a_dead_end():
    c = call()
    reply = continue_step(None, c, "hello can you hear")
    assert "one digit at a time" in reply
    assert c["state"]["step"] == "phone"


def test_missing_zero_three_becomes_confirmed_candidate():
    c = call(name="Rana Example")
    reply = continue_step(None, c, "four five one two three four five six seven")
    assert reply.startswith("I may have missed the start. Is your number 0 3 4 5,")
    assert c["state"]["step"] == "phone_confirm"
    assert c["state"]["phone_inferred"] is True
    assert "date of birth" in continue_step(None, c, "yes")
    assert c["state"]["phone"] == "+923451234567"
    assert "phone_inferred" not in c["state"]


def test_missing_zero_and_plus_92_forms():
    c = call()
    reply = continue_step(None, c, "3451234567")
    assert reply.startswith("I heard 0 3 4 5, 1 2 3, 4 5 6 7.")
    c = call()
    reply = continue_step(None, c, "plus ninety two 345 1234567")
    assert reply.startswith("I heard 0 3 4 5, 1 2 3, 4 5 6 7.")


def test_start_correction_patches_heard_number():
    c = call(phone_heard="451234567", name="Rana Example")
    reply = continue_step(None, c, "shuru mein zero three hai")
    assert reply.startswith("I heard 0 3 4 5, 1 2 3, 4 5 6 7.")
    assert c["state"]["name"] == "Rana Example"
    c = call(step="phone_confirm", phone="+923451234567", phone_inferred=True)
    reply = continue_step(None, c, "pehle zero three hai")
    assert reply.startswith("I heard 0 3 4 5,")
    assert "phone_inferred" not in c["state"]


def test_invalid_number_stays_invalid_without_blame():
    c = call()
    reply = continue_step(None, c, "034512345678")
    assert "I heard 12 digits" in reply
    assert "Pakistani" not in reply
    assert c["state"]["step"] == "phone"
    assert "phone" not in c["state"]
