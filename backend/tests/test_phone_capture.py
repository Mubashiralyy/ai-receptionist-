"""Phone-number capture: partial digits, missing 03, corrections, read-back."""

from backend.app.spoken import digits, phone_entry, read_number


def test_digits_understands_roman_urdu_and_double():
    assert digits("sifar teen double saat") == "0377"
    assert digits("zero three zero zero") == "0300"
    # Every Roman Urdu digit word, including do (2) and chhe (6).
    assert digits("sifar ek do teen char paanch chhe saat aath nau") == "0123456789"


def test_partial_number_continues_across_turns():
    state = {}
    assert phone_entry(state, "zero three four five")
    assert state["phone_buffer"] == "0345"
    assert "4 more digits" in phone_entry(state, "one two three")
    assert phone_entry(state, "four five six seven") is None
    assert state["phone"] == "+923451234567"


def test_missing_leading_03_is_completed_not_rejected():
    # Speech recognition drops the opening "zero three" (0345 case): the
    # remaining nine digits can only be that mobile, so it completes and
    # the booking recap reads the whole number back for an explicit yes.
    for spoken in (
        "four five one two three four five six seven",
        "451234567",
        "three four five one two three four five six seven",
        "3451234567",
    ):
        state = {}
        assert phone_entry(state, spoken) is None
        assert state["phone"] == "+923451234567"
        assert state["phone_inferred"] is True


def test_missing_03_across_turns_still_completes():
    state = {}
    assert "Go ahead" in phone_entry(state, "four five")
    assert phone_entry(state, "one two three four five six seven") is None
    assert state["phone"] == "+923451234567"


def test_roman_urdu_number_in_parts():
    state = {}
    assert phone_entry(state, "sifar teen char paanch")
    assert phone_entry(state, "ek do teen")
    assert phone_entry(state, "char paanch chhe saat") is None
    assert state["phone"] == "+923451234567"


def test_country_code_forms():
    for spoken in (
        "+92 345 1234567",
        "plus nine two three four five one two three four five six seven",
        "92 345 1234567",
        "0092 345 1234567",
        "zero three forty five one two three four five six seven",
        "oh three four five one two three four five six seven",
        "0345-1234567",
    ):
        state = {}
        assert phone_entry(state, spoken) is None, spoken
        assert state["phone"] == "+923451234567"


def test_misheard_digit_words_next_to_digits():
    state = {}
    assert (
        phone_entry(state, "oh tree four five one too three four five sex seven")
        is None
    )
    assert state["phone"] == "+923451234567"
    # Ordinary sentences are untouched by the mishearing table.
    assert digits("this number is for my son") == ""


def test_repeated_start_and_repeated_group_do_not_double_up():
    state = {}
    assert phone_entry(state, "0345")
    assert (
        phone_entry(state, "zero three four five one two three four five six seven")
        is None
    )
    assert state["phone"] == "+923451234567"

    state = {}
    assert phone_entry(state, "0345123")
    assert phone_entry(state, "one two three four five six seven") is None
    assert state["phone"] == "+923451234567"


def test_one_digit_too_many_asks_instead_of_wiping():
    state = {}
    reply = phone_entry(state, "zero three four five one two three four five six seven eight")
    assert "ending in 4 5 6 7" in reply
    assert phone_entry(state, "yes") is None
    assert state["phone"] == "+923451234567"

    state = {}
    assert phone_entry(state, "034512345678")
    assert phone_entry(state, "five six seven eight") is None
    assert state["phone"] == "+923451235678"


def test_last_digit_correction_without_restart():
    state = {}
    spoken = "zero three four five one two three four five six seven"
    assert phone_entry(state, spoken) is None
    assert phone_entry(state, "last digit paanch") is None
    assert state["phone"] == "+923451234565"


def test_roman_urdu_correction():
    state = {}
    assert phone_entry(state, "zero three four five one two three four five six eight") is None
    assert phone_entry(state, "nahi aakhir mein saat hai") is None
    assert state["phone"] == "+923451234567"

    state = {}
    assert phone_entry(state, "03451234568") is None
    assert phone_entry(state, "aakhir mein 567") is None
    assert state["phone"] == "+923451234567"


def test_read_back_groups_digits():
    assert read_number("03451234567") == "0 3 4 5, 1 2 3, 4 5 6 7"
