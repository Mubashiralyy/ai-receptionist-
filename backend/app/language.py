"""Small bilingual scheduling vocabulary. Keep the original utterance in the transcript."""

import re
import unicodedata
from datetime import datetime

COMMANDS = {
    "ہاں": "yes",
    "جی ہاں": "yes",
    "تصدیق": "confirm",
    "نہیں": "no",
    "nahi": "no",
    "nahin": "no",
    "اللہ حافظ": "goodbye",
    "خدا حافظ": "goodbye",
    "کال بند کریں": "end call",
    "دوبارہ کہیں": "repeat",
    "دوبارہ بتائیں": "repeat",
    "پھر بتائیں": "repeat",
    "دوبارہ شروع کریں": "start over",
    "شروع سے": "start over",
    "شکریہ": "thanks",
    "السلام علیکم": "hello",
    "اسلام علیکم": "hello",
    "ہیلو": "hello",
    "سلام": "hello",
    "آپ کیسے ہیں": "how are you",
    "کیسے ہیں": "how are you",
    "aap kaise hain": "how are you",
    "جی": "okay",
    "کوئی بھی": "no preference",
    "پہلا": "first",
    "پہلی": "first",
    "دوسری": "second",
    "دوسرا": "second",
    "تیسرا": "third",
    "تیسری": "third",
    "pehla": "first",
    "doosra": "second",
    "سب سے پہلے": "next available",
    "جو بھی وقت ملے": "next available",
}
WORDS = {
    "آج": "today",
    "کل": "tomorrow",
    "پیر": "monday",
    "منگل": "tuesday",
    "بدھ": "wednesday",
    "جمعرات": "thursday",
    "جمعہ": "friday",
    "ہفتہ": "saturday",
    "اتوار": "sunday",
    "صبح": "morning",
    "دوپہر": "afternoon",
    "شام": "evening",
    "subah": "morning",
    "shaam": "evening",
    "dopahar": "afternoon",
    "پہلا": "first",
    "دوسرا": "second",
    "تیسرا": "third",
    "دانت": "toothache",
    "دانتوں": "dental",
    "جلد": "skin",
    "گھٹنے": "knee",
    "آنکھ": "eye",
    "آنکھوں": "eyes",
    "دل": "heart",
    "کمر": "back",
    "بخار": "fever",
    "کھانسی": "cough",
    "بچہ": "child",
    "بچے": "child",
    "جنرل": "general",
    "چیک اپ": "checkup",
    "جنوری": "january",
    "فروری": "february",
    "مارچ": "march",
    "اپریل": "april",
    "مئی": "may",
    "جون": "june",
    "جولائی": "july",
    "اگست": "august",
    "ستمبر": "september",
    "اکتوبر": "october",
    "نومبر": "november",
    "دسمبر": "december",
    "صفر": "0",
    "ایک": "1",
    "دو": "2",
    "تین": "3",
    "چار": "4",
    "پانچ": "5",
    "چھ": "6",
    "سات": "7",
    "آٹھ": "8",
    "نو": "9",
}
LEXICON = re.compile(r"\b(?:" + "|".join(map(re.escape, WORDS)) + r")\b")
ACTION = re.compile(
    r"اپوائنٹمنٹ|اپائنٹمنٹ|اپوئنٹمنٹ|اپوائنٹ منٹ|وقت لینا|وقت چاہیے|appointment"
)


def normalize(raw, step):
    phrase = unicodedata.normalize("NFC", raw).strip(" ۔،؟!.,?").casefold()
    if phrase in COMMANDS:
        return COMMANDS[phrase]
    if re.search(r"دوا|علاج|تشخیص|دوائی|dawai|ilaaj", phrase):
        return "medical advice"
    if re.search(r"کلینک کہاں|پتہ|ایڈریس|لوکیشن|clinic kahan|clinic kidhar", phrase):
        return "where is the clinic"
    if re.search(r"اوقات|ٹائمنگ|کب کھل|کتنے بجے کھل|clinic kab khul", phrase):
        return "clinic hours"
    if re.search(r"عملے سے|انسان سے|سٹاف سے", phrase):
        return "speak to staff"
    if re.search(
        r"\b(?:appointment|booking)\b.*\b(?:check|chek|kab|confirm|details|bata|status)\b"
        r"|\b(?:check|chek)\b.*\b(?:appointment|booking)\b"
        r"|reference.*(?:yaad nahi|nahi yaad|bhool|nahi pata|nahi hai)"
        r"|(?:yaad nahi|bhool gaya|bhool gayi).*(?:reference|appointment)",
        phrase,
    ):
        return phrase
    if step == "name" or re.search(r"میرا نام|mera naam", phrase):
        return re.sub(
            r"^(?:میرا نام|mera naam) (.+?)(?: ہے| hai)?$", r"my name is \1", phrase
        )
    text = LEXICON.sub(
        lambda m: WORDS[m[0]],
        phrase.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")),
    )
    if "فیس" in phrase:
        return "how much is the consultation fee " + text
    if ACTION.search(phrase) and re.search(
        r"[\u0600-\u06ff]|chahiye|karni|karna|lena|leni|karo", phrase
    ):
        cancel = bool(re.search(r"منسوخ|کینسل|cancel", phrase))
        move = bool(re.search(r"تبدیل|بدل|ری شیڈول|reschedule|badal|change", phrase))
        if (
            re.search(r"نہیں|مت\b|نہ\b|\b(?:nahi|nahin|never|not|don't)\b", phrase)
            or sum((move, cancel, bool(re.search(r"بک\b|\bbook\b", phrase)))) > 1
        ):
            return "do not book or cancel an appointment"
        if cancel:
            return "please cancel my appointment"
        if move:
            return "please reschedule my appointment " + text
        if re.search(r"چاہیے|لینا|لینی|بک|کرنی|کرنا|chahiye|book|leni|lena", phrase):
            return "I want to book an appointment " + text
    if text != phrase:
        return text + ("?" if raw.endswith(("?", "؟")) else "")
    return raw


NAME_INTRO = re.compile(
    r"^(?:(?:actually|sorry|no)[, ]+)?(?:(?:(?:my|his|her|their|the patient's|"
    r"(?:my|the) (?:son|daughter|child)'s) )?(?:(?:correct|full) )?name is|"
    r"change (?:my |the |his |her |their )?name to) "
)


def patient_name(text):
    value = NAME_INTRO.sub("", text.replace("’", "'"))
    value = re.sub(
        r"^(?:i am|i'm|it is|it's|this is|(?:he|she)(?:'s| is) called) ", "", value
    )
    value = re.sub(
        r"\b(?:[a-z][ -]){2,}[a-z]\b", lambda m: re.sub("[ -]", "", m[0]), value
    )
    value = " ".join(value.split()).removeprefix("just ")
    if (
        not 2 <= len(value) <= 80
        or len(value.split()) > 7
        or not re.fullmatch(r"[^\W\d_]+(?:[ '\-’][^\W\d_]+)*", value)
    ):
        return None
    if re.search(
        r"\b(?:yes|no|confirm|book|cancel|appointment|change|don't|not|please|later|instead|time|repeat|what|where|why|how|when|skip|thanks|stop|today|tomorrow|"
        r"just|movies?|films?|cinema|test|testing|nothing|anything|something|nobody|unknown|"
        r"okay|ok|sure|yeah|yep|nope|hello|hi|sorry|wait|hold|listen|who|tell|again|"
        r"my|me|you|your|the|and|this|that|is|are|can|could|would|want|need|"
        r"doctor|clinic|name|number|phone|mobile|general|checkup|patient|morning|afternoon|evening|"
        r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        value,
    ):
        return None
    return value.title()


URDU = {
    "greeting": "السلام علیکم۔ میں آپ کی کیا مدد کر سکتی ہوں؟",
    "wellbeing": "میں ٹھیک ہوں، شکریہ۔ میں آپ کی کیا مدد کر سکتی ہوں؟",
    "thanks": "خوش رہیں۔ کیا آپ کو مزید مدد چاہیے؟",
    "concern": "آپ کس وجہ سے ڈاکٹر سے ملنا چاہتے ہیں؟",
    "date": "آپ کو کون سا دن اور وقت مناسب ہے؟",
    "name": "مریض کا نام بتائیں۔",
    "phone": "مریض کا موبائل نمبر بتائیں۔",
    "age": "مریض کی عمر کتنے سال ہے؟",
    "dob": "مریض کی تاریخ پیدائش سال سمیت بتائیں۔",
    "ref": "اپنی بکنگ کا حوالہ نمبر بتائیں۔",
    "confirm": "تفصیلات درست ہیں تو جی ہاں کہیں۔ رکنے کے لیے نہیں کہیں۔",
    "clarify_action": "کیا آپ اپائنٹمنٹ لینا، تبدیل کرنا یا منسوخ کرنا چاہتے ہیں؟",
    "clarify": "براہ کرم بتائیں کہ آپ کلینک سے کیا مدد چاہتے ہیں۔",
}


def urdu_reply(call, reply):
    """Only translate known prompts. Preserve factual answers and safety messages."""
    s = call["state"]
    step = s.get("step")
    if call["outcome"] in {"Ended", "Booked"}:
        return "میڈی کیئر کال کرنے کا شکریہ۔ اللہ حافظ۔"
    if call.get("intent") == "booking_completed":
        number = s["_batch"]["last_reference"]
        next_step = (
            reply.partition(f"{number}.")[2].strip()
            if step
            else "کیا میں مزید مدد کر سکتی ہوں؟"
        )
        return f"اپائنٹمنٹ بک ہو گئی ہے۔ حوالہ نمبر {number} ہے۔ " + next_step
    if call["outcome"] in {"Cancelled", "Rescheduled"}:
        action = {"Booked": "بک", "Cancelled": "منسوخ", "Rescheduled": "تبدیل"}[
            call["outcome"]
        ]
        return f"آپ کی اپائنٹمنٹ {action} ہو گئی ہے۔ حوالہ نمبر {re.search('[0-9]+', reply)[0]} ہے۔"
    if reply.startswith("Please confirm.") and step == "confirm":
        action = {"book": "بک", "cancel": "منسوخ", "reschedule": "تبدیل"}[s["action"]]
        dt = datetime.fromisoformat(s["starts"])
        details = ""
        if s["action"] == "book":
            details = (
                f"عمر {s['age']} سال۔ موبائل نمبر "
                + " ".join("0" + s["phone"][3:])
                + "۔ "
            )
        return details + (
            f"{s['name']} کی اپائنٹمنٹ ڈاکٹر {s['doctor_name']} کے ساتھ {dt:%d/%m/%Y %I:%M %p} پاکستانی وقت پر {action} کریں؟ "
            + URDU["confirm"]
        )
    if call.get("goal") == "slot" and "has openings on" in reply:
        times = ", ".join(
            datetime.fromisoformat(t).strftime("%I:%M %p") for t in s["choices"][:3]
        )
        prefix = (
            "درخواست کردہ وقت دستیاب نہیں۔ " if reply.startswith("That date") else ""
        )
        return (
            prefix
            + f"ڈاکٹر {s['doctor_name']} کے پاس {s['day']} کو {times} دستیاب ہیں۔ کون سا وقت مناسب ہے؟"
        )
    if not call.get("facts") and call.get("goal") in URDU:
        return URDU[call["goal"]]
    if step in URDU and reply.startswith(
        (
            "How old is the patient",
            "What's the patient's name",
            "What's the patient's mobile",
            "Please give the patient's",
            "Please say the patient's",
            "Please give your booking",
            "Please say yes",
            "What is the registered",
        )
    ):
        return URDU[step]
    return reply
