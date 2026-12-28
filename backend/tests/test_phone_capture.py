"""Phone-number capture: partial digits, missing 03, corrections, read-back."""

from backend.app.spoken import digits, phone_entry, read_number


def test_digits_understands_roman_urdu_and_double():
    assert digits("sifar teen double saat") == "0377"
    assert digits("zero three zero zero") == "0300"


def test_partial_number_continues_across_turns():
    state = {}
    assert phone_entry(state, "zero three four five")
    assert state["phone_buffer"] == "0345"
    assert "4 more digits" in phone_entry(state, "one two three")
    assert phone_entry(state, "four five six seven") is None
    assert state["phone"] == "+923451234567"


def test_missing_leading_03_is_recovered_not_rejected():
    # Speech recognition drops the opening "zero three"; the caller then
    # supplies it and the number completes without starting over.
    state = {}
    reply = phone_entry(state, "four five one two three four five six seven")
    assert "What comes before that?" in reply
    assert phone_entry(state, "zero three") is None
    assert state["phone"] == "+923451234567"


def test_last_digit_correction_without_restart():
    state = {}
    spoken = "zero three four five one two three four five six seven"
    assert phone_entry(state, spoken) is None
    assert phone_entry(state, "last digit paanch") is None
    assert state["phone"] == "+923451234565"


def test_read_back_groups_digits():
    assert read_number("03451234567") == "0 3 4 5, 1 2 3, 4 5 6 7"
