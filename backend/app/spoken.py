"""Parse spoken values only in the appropriate step of one call."""

import re
from datetime import datetime

from .records import phone

UNITS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
NUMBERS = {w: i for i, w in enumerate(UNITS)}
TENS = {
    w: i * 10
    for i, w in enumerate(
        [
            "xx",
            "xx",
            "twenty",
            "thirty",
            "forty",
            "fifty",
            "sixty",
            "seventy",
            "eighty",
            "ninety",
        ]
    )
    if i >= 2
}
DIGIT = {w: str(n) for w, n in NUMBERS.items() if n <= 9}
DIGIT.update(
    {
        "oh": "0",
        "o": "0",
        "nought": "0",
        "sifar": "0",
        "sifr": "0",
        "aik": "1",
        "ayk": "1",
        "ek": "1",
        "do": "2",
        "teen": "3",
        "char": "4",
        "chaar": "4",
        "paanch": "5",
        "panch": "5",
        "chhe": "6",
        "chay": "6",
        "cheh": "6",
        "saat": "7",
        "aath": "8",
        "nau": "9",
    }
)
RESTART = re.compile(
    r"\b(?:oh sorry|sorry|i meant|actually|correction|no wait|let me restart|start (?:the )?number (?:again|over)|i mean|instead|nahi|nahin|غلط|معاف)\b"
)
SUFFIX = re.compile(
    r"\b(?:(?:last|final)(?: (?:mein|main))? (?:([1-9]|one|two|three|four|five|six|seven|eight|nine|ek|do|teen|char|paanch|chhe|saat|aath|nau) )?(?:digit[s]?|number[s]?)"
    r"|(?:aakhir|akhir)(?: (?:mein|main))?"
    r"|(?:akhri|aakhri)(?: (?:digit[s]?|number[s]?))?)\b"
)
# Common speech-recognition mishearings of digit words. These only count when
# they sit next to a real digit, so ordinary sentences stay untouched.
MISHEARD = {"for": "4", "too": "2", "ate": "8", "tree": "3", "sex": "6"}
PHONE_CHANGE = re.compile(
    r"\b(?:change|correct|wrong|fix|different|replace|sorry|actually|i meant|instead|no[, ]|number is|number should|last digit)\b"
)


def digits(text):
    text = text.lower().translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    )
    tokens = re.findall(r"\d+|[a-z]+", text)
    parts = []
    repeat = 1
    for index, token in enumerate(tokens):
        if token in ("double", "triple"):
            repeat = 2 if token == "double" else 3
            continue
        number = DIGIT.get(token, token if token.isdecimal() else "")
        if not number and token in MISHEARD:
            neighbours = tokens[max(0, index - 1) : index] + tokens[index + 1 : index + 2]
            if any(
                neighbour.isdecimal() or neighbour in DIGIT or neighbour in ("double", "triple")
                for neighbour in neighbours
            ):
                number = MISHEARD[token]
        if number:
            parts.append(number * (repeat if len(number) == 1 else 1))
        repeat = 1
    return "".join(parts)


def mobile_digits(text):
    """Interpret paired digits only for mobiles, never for ages or references."""

    grouped = re.sub(
        r"\b(" + "|".join(TENS) + r")\b(?:[ -](" + "|".join(UNITS[1:10]) + r")\b)?",
        lambda m: str(TENS[m[1]] + NUMBERS.get(m[2], 0)),
        text.lower(),
    )
    grouped = re.sub(
        r"\b(" + "|".join(UNITS[10:]) + r")\b", lambda m: str(NUMBERS[m[1]]), grouped
    )
    return digits(grouped)


PREFIX_EDIT = re.compile(
    r"\b(?:before|in front of|at the (?:start|beginning)|prepend|you (?:missed|skipped|forgot)|"
    r"(?:starts?|begins?) with|first (?:\w+ )?digits?)\b"
)
TIME_REQUEST = re.compile(
    r"\b(?:can i come|come in|slot|time|appointment|arrive|today|tomorrow|[ap]\.?m|o'clock)\b|:\d\d"
)


def prefix_edit(text):
    """Return the caller's insertion and optional anchor. Never infer omitted digits."""
    if TIME_REQUEST.search(text) or not PREFIX_EDIT.search(text):
        return None
    parts = re.split(r"\b(?:before|in front of)\b", text, maxsplit=1)
    if len(parts) == 2:
        left, right = parts
        if not mobile_digits(left):
            reverse = re.split(r"\b(?:add|put|insert|say)\b", right, maxsplit=1)
            if len(reverse) != 2:
                return None
            right, left = reverse
        prefix, anchor = mobile_digits(left), mobile_digits(right)
        if prefix and anchor:
            return prefix, anchor
        return None
    prefix = mobile_digits(re.sub(r"\bfirst (?:\w+ )?digits?\b", "", text))
    if prefix:
        return prefix, ""


def local_number(value):
    return "0" + value[3:] if value.startswith("+92") else value


def read_number(value):
    return ", ".join(" ".join(g) for g in (value[:4], value[4:7], value[7:]) if g)


def phone_entry(state, text, previous=None):
    """A completed number stays reversible until the explicit booking confirmation."""
    text = text.lower().replace("’", "'")
    old = state.get("phone_buffer", "")
    edit = prefix_edit(text)
    suffix = SUFFIX.search(text)
    correction = RESTART.split(text)
    fragment = mobile_digits(correction[-1])
    if pending := state.get("phone_pending"):
        # We heard one digit too many and read back our best candidate.
        if re.fullmatch(
            r"(?:yes|yeah|yep|correct|right|okay|ok|sure|haan|ji haan|theek hai|thik hai)[ .!]*",
            text,
        ):
            state.pop("phone_pending", None)
            state.pop("phone_buffer", None)
            state["phone"] = phone(pending)
            return None
        if re.fullmatch(r"(?:no|nope|nahi|nahin|wrong)[ .!]*", text):
            state.pop("phone_pending", None)
            state.pop("phone_buffer", None)
            return "No problem. Let's start the number again, a few digits at a time."
        if fragment and len(fragment) <= 4 and not suffix:
            state.pop("phone_pending", None)
            state.pop("phone_buffer", None)
            state["phone"] = phone(pending[: 11 - len(fragment)] + fragment)
            return None
        if fragment and len(fragment) >= 11:
            state.pop("phone_pending", None)
            old = ""
    if re.search(r"(?:\+|\bplus\b)", correction[-1]) and fragment and not fragment.startswith("92"):
        try:
            international = phone("+" + fragment)
        except ValueError:
            return "Please give the complete international number, starting with plus and the country code."
        for field in ("phone_buffer","replace_digits","phone_restart","prefix_zero","phone_pending","phone_inferred"):
            state.pop(field, None)
        state["phone"] = international
        return None
    if fragment and state.pop("phone_restart", False) and not edit:
        old = ""
        state.pop("phone_buffer", None)
        state.pop("replace_digits", None)
    if re.search(
        r"\b(?:same (?:phone |mobile )?number|use the previous one)\b", text
    ) and not re.search(r"\b(?:no|not|different|don.t)\b", text):
        if not previous:
            return "I don't have a previous number for this call. What mobile number should I use?"
        state.pop("replace_digits", None)
        fragment = local_number(previous)
        old = ""
    if (
        re.search(
            r"\b(?:start (?:the )?number (?:over|again)|clear (?:the )?number)\b", text
        )
        and not fragment
    ):
        for key in ("phone_buffer", "replace_digits", "phone_restart", "prefix_zero", "phone_pending", "phone_inferred"):
            state.pop(key, None)
        return "Okay, let's start the number again."
    if (
        re.match(r"^(?:no[, ]|wait[, ]|let me correct|that should be)", text)
        and fragment
    ):
        old = ""
    if not suffix and len(fragment) >= 11:
        state.pop("replace_digits", None)
    if not edit and old and not old.startswith(("0", "9")) and len(correction) == 1:
        # A missing initial zero can itself arrive on a separate turn.
        if fragment == "0" and not old.startswith("3"):
            state["prefix_zero"] = True
            return "Zero. What comes next?"
        if fragment and state.pop("prefix_zero", False):
            fragment = fragment if fragment.startswith("0") else "0" + fragment
        if fragment in {"0", "03"}:
            edit = (fragment, old)
    if edit:
        state.pop("prefix_zero", None)
        prefix, anchor = edit
        base = state.get("phone_buffer") or local_number(state.get("phone", ""))
        if base.startswith(prefix + anchor):
            value = base
        elif anchor and not base.startswith(anchor):
            return (
                "That doesn't match the start I heard. What are the first four digits?"
            )
        elif re.search(r"\bfirst (?:\w+ )?digits?\b", text) and base.startswith(
            ("03", "92")
        ):
            value = prefix + base[len(prefix) :]
        else:
            value = prefix + base
        state.pop("replace_digits", None)
    elif suffix or state.get("replace_digits"):
        base = old or local_number(state.get("phone", ""))
        if suffix:
            size = int(digits(suffix[1] or "1"))
            fragment = mobile_digits(text[suffix.end() :])
            if len(base) < 10:
                spoken_before = mobile_digits(text[: suffix.start()])
                if len(spoken_before) >= 10:
                    base = spoken_before
            if size == 1 and 1 < len(fragment) <= 4:
                size = len(fragment)
        else:
            size = state["replace_digits"]
        if len(base) < size:
            state.pop("replace_digits", None)
            return (
                "I don't have that many digits yet. Please say the correct beginning."
            )
        if len(fragment) != size:
            state["replace_digits"] = size
            return f"Please say the replacement for the last {size} digit{'s' if size != 1 else ''}."
        state.pop("replace_digits", None)
        value = base[:-size] + fragment
    elif not fragment:
        if old:
            return (
                f"I have {read_number(old)} so far. "
                "Go ahead with the rest, or say start the number again."
            )
        return "You can say the mobile number a few digits at a time, starting with zero three."
    elif (
        old
        and not old.startswith(("0", "9"))
        and fragment.startswith("03")
        and old.startswith(fragment[2:])
    ):
        value = "03" + old
    elif len(correction) > 1 or (
        fragment.startswith(("03", "92", "0092"))
        and (
            len(fragment) >= 11 or (old and not old.startswith(("03", "92", "0", "9")))
        )
    ):
        value = fragment
    elif old and len(fragment) >= 4 and fragment.startswith(old):
        # The caller repeated from the start and kept going; do not double up.
        value = fragment
    elif old and len(fragment) >= 4 and old.startswith(fragment):
        state["phone_buffer"] = old
        return f"I have {read_number(old)} so far. Go ahead with the rest."
    else:
        value = old + fragment
        if len(value) > 11 and old and not fragment.startswith(("03", "92")):
            # Rescue a repeated last group: "...123" then "1234567".
            for overlap in range(min(len(old), len(fragment)), 2, -1):
                if old.endswith(fragment[:overlap]) and len(value) - overlap <= 11:
                    value = old + fragment[overlap:]
                    break
    if (
        value.startswith("0")
        and value.isdigit()
        and len(value) == 11
        and not value.startswith("03")
    ):
        state["phone_buffer"] = value
        return "Please correct the first digits, or say start the number again."
    value = value.removeprefix("00") if value.startswith("0092") else value
    inferred = False
    if value.isdigit() and not value.startswith(("0", "9")):
        # Speech recognition often drops the opening "zero three". A Pakistani
        # mobile is always 03 plus nine digits, so a 9-digit fragment (or a
        # 10-digit one starting with 3) can only be that number with its
        # prefix missing. Complete it; the booking recap reads the whole
        # number back and still needs an explicit yes.
        if value.startswith("3") and len(value) in (9, 10):
            value, inferred = "0" + value, True
        elif len(value) in (8, 9):
            value, inferred = "03" + value, True
    try:
        validated = phone(value)
    except ValueError:
        limit = 12 if value.startswith("92") else 11
        if len(value) > limit:
            if value.startswith("03") and len(value) == 12:
                candidate = value[:11]
                state["phone_buffer"] = candidate
                state["phone_pending"] = candidate
                return (
                    "That was one digit too many. I have the number ending in "
                    f"{read_number(candidate[-4:])}. Say yes if that's right, "
                    "or repeat just the last part."
                )
            state["phone_buffer"] = value[:limit]
            return (
                f"That was a few digits too many. I have {read_number(value[:4])} "
                "at the start. Please repeat just the last part."
            )
        state["phone_buffer"] = value
        if inferred:
            state["phone_inferred"] = True
        if value not in ("0", "00", "009", "9") and not value.startswith(("03", "92")):
            # Short fragment without the prefix: keep listening, never reject.
            return f"I heard {read_number(value)}. Go ahead with the rest."
        if edit:
            return f"I have {read_number(value[:4])} at the start. Go ahead."
        left = limit - len(value)
        if left <= 0:
            state.pop("phone_buffer", None)
            return "That number doesn't match a Pakistani mobile. Can we start with zero three?"
        if left <= 4:
            return f"Got it. Just {left} more digit{'s' if left != 1 else ''}."
        return f"Got {read_number(value[:4])}. Go ahead with the rest."
    state.pop("phone_buffer", None)
    state.pop("prefix_zero", None)
    state.pop("phone_pending", None)
    if inferred:
        state["phone_inferred"] = True
    else:
        state.pop("phone_inferred", None)
    state["phone"] = validated
    return None


def age_years(text):
    if re.search(r"[-−]\s*\d", text):
        return None
    text = text.lower().replace("-", " ").replace("’", "'").strip(" .!,")
    text = re.sub(
        r"^(?:actually |sorry |no,? )?(?:(?:my|his|her|their|the patient's) age is |(?:he|she|i|they|my son|my daughter|my child)(?:'m|'s| is| am| are) |(?:age|aged|i am) |میری عمر )?",
        "",
        text,
    )
    text = re.sub(
        r"\s+(?:years?(?: old)?|yrs?|سال(?: ہے)?|saal(?: ka| ki)?(?: hai)?)$", "", text
    ).strip()
    # Roman Urdu ages: "bees saal", "meri umar pachis hai", "tees".
    text = re.sub(r"^(?:meri |uski |unki )?umar ", "", text)
    text = re.sub(r"\s+hai$", "", text).strip()
    urdu_age = {
        "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14,
        "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18,
        "unnees": 19, "bees": 20, "ikkees": 21, "baees": 22, "taees": 23,
        "chaubees": 24, "pachis": 25, "chhabbees": 26, "sattaees": 27,
        "athaeis": 28, "untees": 29, "tees": 30, "iktees": 31,
        "battees": 32, "taintees": 33, "chauntees": 34, "paintees": 35,
        "chhattees": 36, "saintees": 37, "artees": 38, "untaalees": 39,
        "chalees": 40, "pachaas": 50, "saath": 60, "sattar": 70,
        "assi": 80, "navay": 90, "sau": 100,
    }
    if text in urdu_age:
        return urdu_age[text]
    if re.fullmatch(r"\d{1,3}", text):
        n = int(text)
    else:
        pieces = text.split()
        if len(pieces) == 1:
            n = NUMBERS.get(text, TENS.get(text, -1))
        elif (
            len(pieces) == 2
            and pieces[0] in TENS
            and 0 < NUMBERS.get(pieces[1], -1) < 10
        ):
            n = TENS[pieces[0]] + NUMBERS[pieces[1]]
        elif text in ("one hundred", "a hundred"):
            n = 100
        else:
            return None
    return n if 0 <= n <= 120 else None


HOUR = r"(?:1[0-2]|0?[1-9]|" + "|".join(UNITS[1:13]) + ")"
TIME = re.compile(
    rf"\b(?:(half past|quarter past|quarter to)\s+)?({HOUR})(?:[:. ]([0-5]\d|thirty|fifteen|forty five))?(?:\s*o[' ]?clock)?(?:\s*([ap])\.?\s*m\.?)?\b"
)


def spoken_choice(text, choices):
    """Match only real choices. A bare time must have a unique interpretation."""
    if re.search(r"\b(?:not|don't|instead of|before|after|except)\b", text):
        return None
    phrase = RESTART.split(text)[-1].strip(" ,.")
    options = [datetime.fromisoformat(t) for t in choices]
    selected = set()
    for i, word in enumerate(("first", "second", "third", "fourth")):
        if re.search(rf"\b{word}\b", phrase) and i < len(choices):
            selected.add(choices[i])
    if selected:
        phrase = re.sub(r"\b(?:first|second|third|fourth) one\b", "", phrase)
    for m in TIME.finditer(phrase):
        direction, hour, minute, period = m.groups()
        h = int(hour) if hour.isdecimal() else NUMBERS[hour]
        mm = {"thirty": 30, "fifteen": 15, "forty five": 45}.get(minute, 0)
        if minute and minute.isdecimal():
            mm = int(minute)
        if direction:
            mm = {"half past": 30, "quarter past": 15, "quarter to": 45}[direction]
            h -= int(direction == "quarter to")
        if not period:
            if "morning" in phrase:
                period = "a"
            elif "afternoon" in phrase or "evening" in phrase:
                period = "p"
        found = [
            v
            for v, t in zip(choices, options, strict=True)
            if t.hour % 12 == h % 12
            and t.minute == mm
            and (period is None or (period == "p") == (t.hour >= 12))
        ]
        if len(found) != 1:
            return None
        selected.add(found[0])
    return next(iter(selected)) if len(selected) == 1 else None
