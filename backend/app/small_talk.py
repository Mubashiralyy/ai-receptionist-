"""Recognize low-risk social turns locally. Only fixed topic descriptions reach Groq."""

import re
from typing import NamedTuple


class Topic(NamedTuple):
    pattern: str
    instruction: str
    fallback: str


TOPICS = {
    "day": Topic(
        r"(?:how(?:'s| is| has| was) (?:your|the) day(?: going| been)?(?: so far| today)?|how have you been|what'?s up|how are you(?: doing)?(?: today)?|how(?:'s| is) it going)",
        "Respond warmly to someone asking how your day is. Ask about theirs if appropriate.",
        "I'm doing well, thanks for asking. How's your day going?",
    ),
    "good": Topic(
        r"(?:(?:i'?m|i am|it'?s|it is|it was) )?(?:doing |pretty |very |really )?(?:well|good|fine|great|okay|wonderful|not bad|awesome)(?: too)?(?: thank you| thanks)?(?: and you)?",
        "Acknowledge that the caller is doing well. Don't ask the same question back.",
        "I'm glad to hear that.",
    ),
    "chat": Topic(
        r"(?:can (?:i|we)|could (?:i|we)|i(?:'d| would) like to|i (?:just )?want to|let'?s) (?:just )?(?:chat|talk|have a chat|talk to you)(?: for a (?:bit|minute|moment)| about something else| first)?",
        "They want to chat for a moment. Invite them to say what's on their mind.",
        "Of course. What's on your mind?",
    ),
    "kind": Topic(
        r"(?:you(?:'re| are| sound)(?: so| very| really)? (?:kind|nice|sweet|helpful|friendly|great|amazing)|(?:i )?(?:like|love) your voice|nice to (?:meet|talk to) you)",
        "Acknowledge a friendly compliment briefly and naturally.",
        "That's kind of you to say. Thank you.",
    ),
    "humor": Topic(
        r"(?:(?:could|can|would) you )?(?:tell|give|say|share)(?: me)? (?:a |another )?(?:short |funny |little )?(?:joke|something funny)|make me laugh",
        "Tell one original, short, clean joke about everyday objects. No medical jokes.",
        "Why did the pencil take a break? It was feeling a little pointless.",
    ),
    "nervous": Topic(
        r"(?:i(?:'m| am| feel| get) )?(?:a little |a bit |very |really )?(?:nervous|worried|anxious|scared)(?: about (?:it|this|the visit|my visit|the appointment|my appointment))?",
        "Acknowledge that the caller feels nervous. Offer to go slowly. Never promise an outcome.",
        "Thank you for telling me. We can take this at your pace.",
    ),
    "weather": Topic(
        r"(?:what(?:'s| is)|how(?:'s| is)) (?:the )?weather(?: like)?(?: today| there| outside)?",
        "Say honestly that you have no live weather feed. Don't guess the weather.",
        "I can't see the weather from here. What's it like where you are?",
    ),
    "interests": Topic(
        r"(?:what (?:do you like to do|are your hobbies|do you do for fun)|do you have (?:any )?hobbies)",
        "Answer a question about hobbies playfully but honestly as a virtual assistant. Ask what they enjoy.",
        "I don't have hobbies the way people do, but I love a good word puzzle. What about you?",
    ),
    "color": Topic(
        r"what(?:'s| is) your favou?rite colou?r|what colou?r do you like(?: best)?",
        "Pick a color hypothetically and give a playful reason.",
        "I'd pick blue. It makes me think of a clear sky. How about you?",
    ),
    "busy": Topic(
        r"are you (?:busy|tired|bored|still working)(?: right now| today)?|do you (?:sleep|get tired|need a break)",
        "Explain that you're a virtual assistant with time to listen. Don't make claims about staff.",
        "I'm here and listening. We can take our time.",
    ),
}

SYSTEM = (
    "You are the virtual receptionist on a voice call. Reply to the social moment in plain English. "
    "Use at most two short sentences and 32 words. Sound natural, never force a booking prompt. "
    "Do not invent a personal history. No clinic facts, patient details, personal questions about health, "
    "medical advice, promises, numbers, instructions or claims of completing an action."
)

BLOCKED = re.compile(
    r"\b(?:appointments?|book\w*|schedul\w*|confirm\w*|cancel\w*|reserv\w*|clinic|staff|doctor|dr|nurse|"
    r"health|medicine|medication|medical|dose|take|pain|symptoms?|advice|treatment|hospital|emergency|"
    r"guarantee\w*|promise\w*|transfer\w*|sav\w*|sent|call back|address|name|age|date|number|phone|email|mobile|password)\b",
    re.IGNORECASE,
)


def topic_for(text, previous):
    phrase = " ".join(re.findall(r"[\w']+", text.lower().replace("’", "'")))
    phrase = re.sub(
        r"^(?:(?:um|hey|oh|by the way|anyway|sorry|please|well) )+", "", phrase
    )
    for topic, item in TOPICS.items():
        if topic == "good" and previous not in {"day", "wellbeing", "good"}:
            continue
        if re.fullmatch(item.pattern, phrase):
            return topic
    if previous == "humor" and phrase in {
        "another joke please",
        "another one",
        "one more",
        "one more please",
    }:
        return "humor"


def social_line(topic, line):
    if (
        not re.fullmatch(r"[a-zA-Z ,.'’?!–—-]{4,200}", line)
        or len(line.split()) > 32
        or BLOCKED.search(line)
    ):
        return None
    if topic == "weather" and not re.search(
        r"can't|cannot|don't|no live|unable", line, re.IGNORECASE
    ):
        return None
    return line
