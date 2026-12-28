"""Conservative administrative interruption rules. These do not provide triage."""

import re
import unicodedata

ALERT = re.compile(
    r"""
\b(emergency|ambulance|chok(?:e|ing)|unconscious|unresponsive|collapsed?|seizures?|stroke|heart\ attack|overdos\w*|poison\w*|dying|behosh)\b
|(?:can\s*t|cannot|cant|unable\ to|not|isn\s*t|isnt|stopped|struggl\w*\ to|hard\ to|difficulty|trouble)\ (?:catch\ (?:my|his|her)\ )?breath
|gasping|short(?:ness)?\ of\ breath|breath\w*\ (?:problem|difficult|trouble)|(?:lips|face).{0,18}blue
|chest.{0,25}(?:pain|tight|pressure|hurt|crush|heavy|ache)|(?:pain|pressure|tight\w*|crushing).{0,20}chest
|(?:severe|heavy|uncontrolled|profuse|won\ t\ stop).{0,20}bleed|bleed\w*.{0,20}(?:heav|stop|sever|bad)
|blood.{0,25}(?:won\ t\ stop|fast)|lot\ of\ blood|passed\ out|(?:not|isn\ t)\ (?:responding|moving)|won\ t\ wake
|face.{0,20}droop|sudden.{0,25}(?:weak|speak|slur|numb)|slurred\ speech|one\ side.{0,18}weak
|throat.{0,15}clos|tongue.{0,15}swell|severe\ allergic|too\ many\ pills|suicid|(?:kill|harm|hurt)\ myself
|serious\ head\ injury|bad\ road\ accident|saa?ns.{0,20}(?:nahi|nai|mushkil)|seen[ae].{0,20}dard|khoon.{0,14}beh
|sudden\w*.{0,24}(?:vision|blind|severe\ pain|worst\ headache)|(?:lost|loss\ of).{0,10}vision|(?:can\ t|cannot|cant)\ see\b
|(?:sudden\w*.{0,16}severe|unbearable|excruciating).{0,18}(?:pain|ache)|vomit\w*.{0,12}blood
""",
    re.VERBOSE,
)


def emergency(text):
    words = " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))
    return bool(
        ALERT.search(words)
        or re.search(
            r"ایمرجنسی|ایمبولینس|بے ہوش|بیہوش|دل کا دورہ|فالج|خودکشی|"
            r"سینے?.{0,24}(?:درد|دباؤ)|سانس.{0,24}(?:نہیں|مشکل|دقت|بند)|خون.{0,18}(?:بہہ|بہ رہا|نہیں رک)",
            words,
        )
    )
