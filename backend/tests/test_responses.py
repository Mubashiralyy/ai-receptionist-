import pytest
from backend.app.dialogue import respond
from backend.app.database import Session
from backend.app.safety import emergency


@pytest.mark.parametrize(
    "utterance,expected",
    [
        ("What is your address?", "Crescent Lane"),
        ("How much is an ECG?", "1300"),
        ("What time do you open?", "9 am"),
        ("book me with Dr Hassan", "Dr Hassan"),
        ("Can I have a human?", "message"),
        ("what is Dr Malik's fee", "1800"),
        ("Where is your clinic located?", "Lahore"),
        ("Should I take antibiotics?", "qualified"),
        ("What specialties are available?", "Cardiology"),
        ("List your doctors", "Ayesha"),
        ("what are your opening hours", "7 pm"),
        ("What services are available?", "ECG"),
    ],
)
def test_reply(accounts, utterance, expected):
    call = {"state": {}}
    with Session() as db:
        assert expected.lower() in respond(db, call, utterance).lower()


@pytest.mark.parametrize(
    "utterance",
    [
        "I can't come today",
        "Where is your parking?",
        "I have a new phone",
        "Can I change my visit?",
    ],
)
def test_no_false_alarm(utterance):
    assert not emergency(utterance)
