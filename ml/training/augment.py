"""Training-only augmentation of synthetic caller phrases. Never reads clinic records."""

import random
import re

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from .corpus import EVAL, corpus, normalize

OUT = EVAL / "v3"
SEED = 4703
# Additional synthetic examples cover command switches, indirect requests, and Urdu script.
SEEDS = {
    "book_appointment": "pencil me in for a checkup|I need a new visit with a clinician|arrange an appointment for my father|nayi appointment lagwa dein|doctor se milne ka time book karna hai|میری اپائنٹمنٹ بک کریں|ڈاکٹر سے ملنے کا وقت لینا ہے|مجھے معائنہ کروانا ہے",
    "cancel_appointment": "take me off the schedule|drop the visit I reserved|I need to call off my appointment|mera number cancel kar dein|booking khatam karni hai|میری اپائنٹمنٹ منسوخ کریں|میری بکنگ کینسل کر دیں|میں اپنا وقت منسوخ کرنا چاہتا ہوں",
    "reschedule_appointment": "push my existing booking back a week|move my consultation forward|I need a different day for my booking|meri appointment agle hafte kar dein|purana time badalna hai|اپائنٹمنٹ کا وقت بدل دیں|میری بکنگ آگے کر دیں|مجھے دوسری تاریخ چاہیے",
    "doctor_availability": "who can see me the soonest|do any doctors have free slots|what day does the dentist sit|doctor kab milenge|kal kaun sa doctor free hai|ڈاکٹر کب دستیاب ہیں|کس دن ڈاکٹر ملیں گے|کیا آج کوئی ڈاکٹر موجود ہے",
    "doctor_information": "who are the doctors here|what are the doctor's qualifications|which doctors have the most experience|doctors ke naam batao|doctor ka tajurba kya hai|ڈاکٹروں کے نام بتائیں|ڈاکٹر کی تعلیم کیا ہے|کون سے ڈاکٹر کام کرتے ہیں",
    "specialty_information": "what departments are there|do you have a department for children|what specialties do you cover|kaun se shobay hain|kya skin ka department hai|کون سے شعبے ہیں|آپ کے پاس کون سے ماہرین ہیں|بچوں کا شعبہ ہے",
    "clinic_timings": "when can I come by|are you still open|what time does reception finish|clinic kis waqt band hota hai|jumay ko kitni der tak khula hai|کلینک کب کھلتا ہے|آپ کے اوقات کیا ہیں|اتوار کو کلینک بند ہے",
    "consultation_fees": "what do I pay to see a doctor|how expensive is a standard visit|how much is a consultation|doctor ki fees kitni hogi|checkup ke kitne paise hain|ڈاکٹر کی فیس کتنی ہے|معائنے کا خرچہ کیا ہے|چیک اپ کی فیس بتائیں",
    "service_information": "which tests do you run|what facilities are on site|can I get blood work done|lab mein konse test hote hain|aap ki services kya hain|کون سی سہولیات ہیں|کیا خون کا ٹیسٹ ہوتا ہے|آپ کی خدمات کیا ہیں",
    "location_information": "where is it exactly|where can I find your clinic|the nearest landmark please|aap ka clinic kidhar hai|mujhe rasta samjha den|کلینک کہاں ہے|اپنا پتہ بتائیں|میں وہاں کیسے پہنچوں",
    "greeting": "can you hear me clearly|are you there|how have you been|assalam o alaikum|aap ko meri awaz aa rahi hai|السلام علیکم|آپ کیسے ہیں|کیا میری آواز آ رہی ہے",
    "human_assistance": "connect me with a real person|I need the front desk to call me back|let me speak with the manager|staff se baat karni hai|kisi insan se baat karwa dein|عملے سے بات کروائیں|مجھے کسی انسان سے بات کرنی ہے|مجھے واپس کال کریں",
    "emergency": "I have severe chest pain|my father is unconscious|I am unable to breathe|seene mein bohat dard hai|saans nahi aa rahi|میرے سینے میں درد ہے|سانس نہیں آ رہی|مریض بے ہوش ہے",
    "other": "tell me the weather|how did the match end|I need a taxi|aaj mausam kaisa hai|koi gana sunao|موسم کیسا ہے|ایک لطیفہ سنائیں|میچ کون جیتا",
}
OPENERS = {
    "English": [
        "Hi there",
        "Sorry to interrupt",
        "I wanted to ask",
        "Excuse me",
        "One more thing",
        "Actually",
        "Just checking",
        "If you can hear me",
        "Hello reception",
        "Um",
        "Sorry I meant",
        "Quick question",
        "Can you help",
        "I'm calling because",
        "Before I go",
        "To be clear",
    ],
    "Roman Urdu or mixed": [
        "Ji",
        "Acha",
        "Sunain",
        "Assalam alaikum",
        "Excuse me",
        "Hello",
        "Ek baat poochni thi",
        "Please",
        "Ji haan",
        "Darasal",
        "Maaf kijiye",
        "Waise",
        "Zara sunain",
        "Acha ji",
        "Ek minute",
        "Asal mein",
    ],
    "Urdu": [
        "جی",
        "اچھا",
        "معاف کیجیے",
        "ایک بات اور",
        "براہ کرم",
        "سنیں",
        "اسلام علیکم",
        "ہیلو",
        "اصل میں",
        "ذرا سنیں",
        "ایک منٹ",
        "جناب",
        "کیا آپ سن رہے ہیں",
        "جی اچھا",
        "محترم",
        "میرا مطلب ہے",
    ],
}
ENDINGS = {
    "English": [
        "",
        "please",
        "if possible",
        "can you help",
        "that's what I meant",
        "can you hear me",
        "thanks",
        "could you check",
    ],
    "Roman Urdu or mixed": [
        "",
        "please",
        "ji",
        "zara",
        "agar mumkin ho",
        "bata dein",
        "shukriya",
        "aap sun rahe hain",
    ],
    "Urdu": [
        "",
        "براہ کرم",
        "جی",
        "شکریہ",
        "اگر ممکن ہو",
        "ذرا بتائیں",
        "کیا آپ سن رہے ہیں",
        "میرا یہی مطلب ہے",
    ],
}


def language(text, previous):
    if re.search(r"[\u0600-\u06ff]", text):
        return "Urdu"
    if previous == "Roman Urdu or mixed" or re.search(
        r"\b(hai|hain|aap|mera|kar|kya|kab|meri|aa|kitni|hain|ka|se|kaun|kahan|ki|kal|ji|mujhe|mein|alaikum|hote|sunao)\b",
        text.lower(),
    ):
        return "Roman Urdu or mixed"
    return "English"


def generate():
    frame = corpus()
    rng = random.Random(SEED)
    seen = set(frame.text.map(normalize))
    held = frame[frame.split != "train"]
    blocked = {tuple(sorted(normalize(x).split())) for x in held.text}
    index = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    hold = index.fit_transform(held.text)
    added = []
    for label, phrases in SEEDS.items():
        originals = frame[(frame.split == "train") & (frame.label == label)]
        sources = [(r.text, r.language, r.family) for r in originals.itertuples()]
        for k, phrase in enumerate(phrases.split("|")):
            sources.extend([(phrase, "", f"v3/{label}/{k}")] * 4)
        candidates = []
        for phrase, lang, family in sources:
            lang = language(phrase, lang)
            for lead in rng.sample(OPENERS[lang], 10):
                tail = rng.choice(ENDINGS[lang])
                variant = f"{lead}, {phrase}" + (f", {tail}" if tail else "")
                key = normalize(variant)
                if key in seen or tuple(sorted(key.split())) in blocked:
                    continue
                seen.add(key)
                candidates.append((variant, label, lang, family, "train"))
        # Drop near copies of validation/test phrases before fitting any model.
        scores = (
            (index.transform([r[0] for r in candidates]) @ hold.T)
            .max(axis=1)
            .toarray()
            .ravel()
        )
        kept = [
            row for row, score in zip(candidates, scores, strict=True) if score < 0.89
        ]
        if len(kept) < 700:
            raise ValueError(f"Insufficient unique training variants for {label}")
        added.extend(rng.sample(kept, 700))
    data = pd.concat(
        [frame, pd.DataFrame(added, columns=frame.columns)], ignore_index=True
    )
    if (
        data.groupby("family").split.nunique().max() != 1
        or data.text.map(normalize).duplicated().any()
    ):
        raise ValueError("Overlapping splits")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "labeled_dataset.csv"
    content = data.to_csv(index=False, lineterminator="\n")
    if path.exists() and path.read_text(encoding="utf8") != content:
        raise ValueError("Dataset changed. Start a new experiment.")
    path.write_text(content, encoding="utf8", newline="")
    print(
        "Independent partitions retained",
        data.split.value_counts().to_dict(),
        flush=True,
    )
    return data


if __name__ == "__main__":
    generate()
