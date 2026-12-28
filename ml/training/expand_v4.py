"""Generate the v4 intent expansion (synthetic, in-repo, no external data).

Authored seed phrases per intent (English, Roman Urdu/mixed, family and
multiple-booking phrasings, vague requests) are expanded with polite
openers/closers, fillers and simulated transcription noise. Every variant
of one seed stays in one family and one split, so near-duplicates cannot
leak between train and validation. The v4 test phrases are authored
separately, never transformed, and screened against all training text.

Run: python -m ml.training.expand_v4
Writes ml/datasets/expansion_v4.csv and ml/datasets/fresh_test_v4.csv.
"""

import csv
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets"
SEED = 4704

# label -> (english seeds, roman urdu / mixed seeds)
SEEDS = {
    "book_appointment": (
        [
            "book an appointment for my son",
            "my daughter also needs a visit",
            "two appointments for my children please",
            "book for me and my wife both",
            "my father needs to see a doctor this week",
            "can I get three slots for the family",
            "appointment for my mother tomorrow morning",
            "book a checkup for the baby",
            "I want to see the skin doctor",
            "need a dental appointment on friday",
            "book me with any available doctor today",
            "my brother also wants an appointment",
        ],
        [
            "mere do bachon ki appointment kar dein",
            "meri beti ke liye bhi time chahiye",
            "ammi abu dono ki booking karni hai",
            "mere bete ko doctor ko dikhana hai",
            "teen appointments chahiye ghar walon ke liye",
            "bhai ki bhi appointment laga dein",
            "kal ke liye mera number laga dein",
            "bachay ka checkup karwana hai",
            "mujhe aur meri biwi ko dono ko dikhana hai",
            "dadi ke liye appointment book kar dein",
            "aaj hi doctor se milna hai koi time dein",
            "choti beti ke liye bhi ek slot rakh dein",
        ],
    ),
    "check_appointment": (
        [
            "check my appointment please",
            "can you check my existing appointment",
            "when is my appointment",
            "what time is my appointment tomorrow",
            "which doctor is my appointment with",
            "is my appointment confirmed",
            "tell me the details of my booking",
            "I booked earlier can you check it",
            "what is the status of my appointment",
            "check the appointment I made yesterday",
            "remind me about my upcoming visit",
            "do I have an appointment this week",
        ],
        [
            "meri previous appointment check karo",
            "meri appointment kab hai",
            "appointment confirm hai kya",
            "kis doctor ke paas meri appointment hai",
            "kis time par appointment hai meri",
            "meri booking ki details bata dein",
            "main ne appointment li thi us ka batao",
            "kal wali appointment check kar dein",
            "meri appointment ka status bata dein",
            "jo appointment book ki thi wo kab hai",
            "reference number se check kar dein meri booking",
            "meri purani appointment ka batao zara",
        ],
    ),
    "cancel_appointment": (
        [
            "cancel my appointment please",
            "I cannot come tomorrow cancel it",
            "please remove my booking for friday",
            "my son will not be coming cancel his visit",
            "cancel both appointments we booked",
            "I need to cancel because of travel",
            "drop my appointment I am feeling better",
            "cancel the visit for my daughter",
            "we will not make it please cancel",
            "cancel my booking and my wife's too",
            "please cancel tomorrow's appointment",
            "I want to cancel the slot I took",
        ],
        [
            "meri appointment cancel kar dein",
            "kal nahi aa sakta booking khatam kar dein",
            "beti ki appointment cancel karni hai",
            "dono appointments cancel kar dein",
            "safar ki wajah se cancel karna parega",
            "mera number cancel kar do please",
            "aaj wali booking rehne dein cancel kar dein",
            "bachay ki appointment khatam kar dein",
            "hum nahi aa payenge cancel kar dein",
            "meri aur ammi ki booking cancel kar dein",
            "jo time liya tha wo cancel kar dein",
            "appointment mansookh kar dein",
        ],
    ),
    "reschedule_appointment": (
        [
            "move my appointment to next week",
            "can I change my booking to saturday",
            "reschedule my daughter's visit please",
            "I need a later time instead",
            "shift my appointment to the evening",
            "change both appointments to monday",
            "my son's visit needs a new date",
            "can we do the same appointment a day later",
            "move it from morning to afternoon",
            "reschedule because I have an exam",
            "please give me another day for the same doctor",
            "change my wife's appointment time",
        ],
        [
            "meri appointment agle hafte kar dein",
            "time badal dein shaam ka kar dein",
            "beti ki booking dusre din kar dein",
            "kal ki jagah parson kar dein",
            "dono appointments monday ko kar dein",
            "subah wala time nahi chalega baad ka dein",
            "meri booking aage kar dein ek din",
            "exam hai is liye date change kar dein",
            "ammi ka time badalna hai",
            "woh wali appointment dusre waqt par rakh dein",
            "ek din aage kar dein please",
            "meri biwi ka time change kar dein",
        ],
    ),
    "doctor_availability": (
        [
            "which doctor is available today",
            "is the child specialist in tomorrow",
            "who can see my son the soonest",
            "any lady doctor available this evening",
            "when is the dentist free",
            "is Dr Khan sitting today",
            "what days does the skin doctor come",
            "any openings for my daughter this week",
            "which doctors are on duty on sunday",
            "is there a free slot tomorrow morning",
            "when can my father be seen earliest",
            "do you have any doctor free right now",
        ],
        [
            "aaj kaun sa doctor available hai",
            "bachon wala doctor kal hoga",
            "sab se jaldi kis doctor ka time milega",
            "shaam ko koi lady doctor hongi",
            "danton wala doctor kab free hai",
            "doctor sahab aaj baithe hain kya",
            "skin wale doctor kis din aate hain",
            "is hafte beti ke liye koi slot khali hai",
            "itwar ko kaun doctor hoga",
            "kal subah koi time khali hai",
            "abu ko sab se pehle kab dikha sakte hain",
            "abhi koi doctor free hai kya",
        ],
    ),
    "doctor_information": (
        [
            "who are the doctors at this clinic",
            "tell me about Dr Ahmed qualifications",
            "how experienced is the child specialist",
            "which doctor is best for skin problems",
            "names of your doctors please",
            "is there a female doctor for my daughter",
            "what is the dentist's experience",
            "tell me about your senior doctor",
            "who treats heart patients here",
            "doctor ki details bata dein please",
            "how many doctors do you have",
            "which doctor should my father see",
        ],
        [
            "yahan kaun kaun se doctor hain",
            "doctor sahab ki qualification kya hai",
            "bachon wale doctor ka tajurba kitna hai",
            "skin ke liye kaun sa doctor acha hai",
            "doctors ke naam bata dein",
            "beti ke liye lady doctor hain kya",
            "danton wale doctor kitne experienced hain",
            "senior doctor ke bare mein bataein",
            "dil ke mareez ko kaun dekhta hai",
            "doctor ki tafseel bata dein",
            "kul kitne doctor hain clinic mein",
            "abu ko kis doctor ko dikhayein",
        ],
    ),
    "specialty_information": (
        [
            "what departments do you have",
            "do you have a children department",
            "is there a dental section here",
            "which specialties are available",
            "do you treat skin problems",
            "is eye specialist available at this clinic",
            "what kind of doctors sit here",
            "do you have heart department",
            "is there a department for women",
            "which clinic services departments list",
            "do you have bone specialist department",
            "what specialities does medicare cover",
        ],
        [
            "aap ke yahan kaun se departments hain",
            "bachon ka department hai kya",
            "danton ka shoba hai yahan",
            "kaun kaun si specialties hain",
            "skin ka ilaaj hota hai yahan",
            "aankhon wala doctor hai clinic mein",
            "kis kis ke doctor baithe hain",
            "dil ka department hai kya",
            "aurton ke liye department hai",
            "departments ki list bata dein",
            "haddi wale doctor ka shoba hai",
            "medicare mein kaun se shobay hain",
        ],
    ),
    "clinic_timings": (
        [
            "what are the clinic timings",
            "when does the clinic open",
            "are you open on sunday",
            "what time do you close at night",
            "clinic hours on friday please",
            "is the clinic open right now",
            "morning timings kya hain",
            "when does reception start",
            "are you open during lunch",
            "holiday par clinic khula hota hai",
            "evening shift timings please",
            "last patient kis time tak lete hain",
        ],
        [
            "clinic ke timings kya hain",
            "clinic kis time khulta hai",
            "itwar ko khula hota hai kya",
            "raat ko kitne baje band hota hai",
            "jumay ke timings bata dein",
            "abhi clinic khula hai kya",
            "subah kitne baje shuru hota hai",
            "reception kab se kab tak hai",
            "dopeher ko band hota hai kya",
            "chutti wale din clinic khulta hai",
            "shaam ki shift kab tak hai",
            "aakhri mareez kitne baje tak dekhte hain",
        ],
    ),
    "consultation_fees": (
        [
            "what is the consultation fee",
            "how much does the child doctor charge",
            "fees for dental checkup please",
            "doctor ki fees kitni hai",
            "what will two appointments cost",
            "price of a general consultation",
            "how much for my daughter's visit",
            "skin doctor charges kitne hain",
            "is there a discount for family bookings",
            "total fee for both children",
            "checkup ke paise kitne lagenge",
            "what do you charge per visit",
        ],
        [
            "consultation ki fees kitni hai",
            "bachon wale doctor kitne lete hain",
            "danton ke checkup ki fees bata dein",
            "doctor sahab ki fees kya hai",
            "do appointments ke kitne paise honge",
            "general checkup ka rate kya hai",
            "beti ki visit ki fees kitni hogi",
            "skin wale doctor ke charges bata dein",
            "family booking par discount hai kya",
            "dono bachon ki kul fees kitni hogi",
            "checkup par kitna kharcha aayega",
            "har visit ke kitne paise lete hain",
        ],
    ),
    "service_information": (
        [
            "which services are offered here",
            "do you do blood tests here",
            "is ultrasound available",
            "do you have a laboratory",
            "vaccination for children available hai",
            "what facilities are at the clinic",
            "do you do x ray here",
            "is pharmacy inside the clinic",
            "do you offer home visits",
            "ecg ki sahulat hai kya",
            "what tests can I get done",
            "do you have emergency service",
        ],
        [
            "aap kya kya services dete hain",
            "khoon ke test yahan hote hain kya",
            "ultrasound ki sahulat hai",
            "lab hai clinic mein kya",
            "bachon ko teekay lagte hain yahan",
            "clinic mein kya sahulatain hain",
            "x ray hota hai yahan kya",
            "dawaiyon ki dukaan andar hai kya",
            "ghar par visit karte hain kya",
            "ecg ho jata hai yahan",
            "kaun kaun se test ho sakte hain",
            "emergency service hai aap ke paas",
        ],
    ),
    "location_information": (
        [
            "clinic is located where exactly",
            "clinic ka address bata dein",
            "is there parking available",
            "how do I reach your clinic",
            "nearest bus stop konsa hai",
            "where should I park my car",
            "clinic kis area mein hai",
            "landmark near the clinic please",
            "do you have wheelchair access",
            "building mein lift hai kya",
            "which road is the clinic on",
            "parking ki jagah hai bahar",
        ],
        [
            "clinic kahan waqay hai",
            "mujhe clinic ka pata bata dein",
            "parking ki sahulat hai kya",
            "clinic tak kaise pahunchoon",
            "sab se qareeb bus stop kaun sa hai",
            "gaari kahan khari karoon",
            "clinic kis ilaqay mein hai",
            "qareeb koi mashhoor jagah bata dein",
            "wheelchair ja sakti hai andar",
            "building mein lift hai ya seerhiyan hain",
            "clinic kis road par hai",
            "bahar parking mil jati hai kya",
        ],
    ),
    "greeting": (
        [
            "assalam o alaikum",
            "hello good morning",
            "hi how are you",
            "good evening medicare",
            "salam bhai",
            "hello can you hear me",
            "aoa I am calling from home",
            "good afternoon",
            "hey there",
            "salam alaikum jee",
            "hello hello awaz aa rahi hai",
            "hi assalamualaikum",
        ],
        [
            "assalam o alaikum jee",
            "salam main bol raha hoon",
            "hello jee kaise hain aap",
            "subah bakhair",
            "shaam bakhair jee",
            "salam aap sun rahe hain",
            "jee assalam o alaikum",
            "hello awaz aa rahi hai meri",
            "salam alaikum medicare",
            "jee hello",
            "assalamualaikum bhai sahab",
            "hello jee main hazir hoon",
        ],
    ),
    "human_assistance": (
        [
            "connect me to a human please",
            "I want to talk to staff",
            "operator se baat karwa dein",
            "please transfer me to reception",
            "kisi banday se baat karni hai",
            "I need a real person",
            "manager se baat ho sakti hai",
            "leave a message for the doctor",
            "staff ko mera number de dein call kar lein",
            "talk to someone please not machine",
            "receptionist se baat karwao",
            "insan se baat karni hai jee",
        ],
        [
            "mujhe kisi insan se baat karwa dein",
            "staff se baat karni hai",
            "operator ko mila dein please",
            "reception par transfer kar dein",
            "kisi asal banday se baat ho",
            "machine se baat nahi karni",
            "manager sahab se baat karni hai",
            "doctor ke liye message chhor dein",
            "staff ko keh dein mujhe call kar lein",
            "kisi se baat karwa dein jee",
            "reception wali baji se baat karni hai",
            "banday ko phone dein",
        ],
    ),
    "emergency": (
        [
            "my father has severe chest pain",
            "bacha behosh ho gaya hai",
            "I cannot breathe properly",
            "heavy bleeding ho rahi hai",
            "my mother fell and cannot move",
            "seene mein shadeed dard hai",
            "patient is unconscious please help",
            "saans ruk rahi hai jaldi karein",
            "my child swallowed something poisonous",
            "dil ka dora par raha hai lagta hai",
            "she is having fits right now",
            "khoon bohat beh raha hai ruk nahi raha",
        ],
        [
            "abu ko seene mein bohat dard hai",
            "meri beti behosh ho gayi hai",
            "mujhe saans nahi aa rahi",
            "zakham se khoon ruk nahi raha",
            "ammi gir gayi hain uth nahi sakti",
            "dil mein shadeed takleef hai",
            "mareez behosh para hai madad karein",
            "bachay ko saans ki takleef hai bohat",
            "bachay ne zehreeli cheez kha li hai",
            "lagta hai heart attack ho raha hai",
            "usko doray par rahe hain abhi",
            "khoon beh raha hai bohat zyada",
        ],
    ),
    "other": (
        [
            "what is the weather today",
            "aaj match kaun jeeta",
            "tell me a joke please",
            "mujhe gana sunao",
            "who is the prime minister",
            "cricket score batao",
            "I need a taxi number",
            "khana order karna hai",
            "what is your favourite colour",
            "bijli ka bill kitna aaya hoga",
            "tell me a story",
            "mobile recharge karwa dein",
            "will it rain this evening",
            "when is the next cricket match",
            "how do I make good chai",
            "my phone battery is weak",
            "which bike should I purchase",
            "where can I order biryani",
            "I cannot concentrate on my studies",
            "sleep does not come at night",
            "how to patch up with my friend",
            "suggest a funny movie tonight",
            "what is the gold price today",
            "how to lose weight fast",
        ],
        [
            "aaj mausam kaisa hai",
            "shaam ko barish hogi kya",
            "agla match kab hai cricket ka",
            "achi chai kaise banti hai",
            "mobile ki battery kamzor hai",
            "kaun si bike loon main",
            "biryani kahan se mangwaoon",
            "parhai mein dhyaan nahi lagta",
            "raat ko neend nahi aati mujhe",
            "dost ko manana kaise hai",
            "koi mazay ki film bata dein",
            "sonay ka rate kya hai aaj",
            "wazan kam kaise karoon jaldi",
            "match ka result kya hua",
            "koi latifa sunao",
            "ek gana suna dein",
            "wazir e azam kaun hai",
            "cricket ka score bata dein",
            "taxi ka number chahiye",
            "pizza order karna tha",
            "aap ka pasandeeda rang kaun sa hai",
            "gas ka bill kab aayega",
            "kahani sunao koi",
            "mere mobile mein balance dalwa dein",
        ],
    ),
}


# Messy real-conversation seeds added 28 Dec 2026: complaints, insurance,
# reports, symptoms, corrections and vague follow-ups, so the classifier
# recognises how callers actually talk. Same family/split rules apply.
EXTRA_SEEDS = {
    "book_appointment": (
        ["my knee hurts since yesterday need to see someone",
         "I have fever and cough book me in",
         "not tomorrow day after tomorrow evening please"],
        ["ghutne mein dard hai doctor ko dikhana hai",
         "bukhar aur khansi hai appointment laga dein",
         "kal nahi parso shaam ko time dein"],
    ),
    "check_appointment": (
        ["I booked last week when do I come",
         "is my visit still on for friday",
         "which doctor did I book with"],
        ["main ne booking ki thi kab aana hai",
         "meri booking pakki hai na",
         "kis doctor ke paas number laga tha mera"],
    ),
    "cancel_appointment": (
        ["sorry we cannot come please cancel",
         "cancel it I will book again later"],
        ["maazrat nahi aa sakte cancel kar dein",
         "abhi cancel kar dein baad mein booking karenge"],
    ),
    "reschedule_appointment": (
        ["same appointment but in the evening instead",
         "move it two days later please"],
        ["wohi appointment shaam ko kar dein",
         "do din baad kar dein meri booking"],
    ),
    "doctor_availability": (
        ["any doctor free this evening",
         "who can see my mother today"],
        ["aaj shaam koi doctor khali hai",
         "ammi ko aaj kaun doctor dekh sakta hai"],
    ),
    "doctor_information": (
        ["is the skin doctor experienced",
         "tell me about your child specialist"],
        ["jild wale doctor ka tajurba kaisa hai",
         "bachon wale doctor ke baare mein bataein"],
    ),
    "specialty_information": (
        ["which departments are in this clinic",
         "do you have a department for bones"],
        ["is clinic mein kaun kaun se shobe hain",
         "haddiyon ka shoba hai yahan kya"],
    ),
    "clinic_timings": (
        ["are you open right now",
         "what time does the clinic close"],
        ["abhi clinic khula hai kya",
         "clinic band kab hota hai"],
    ),
    "consultation_fees": (
        ["how much will the visit cost in total",
         "fee for the skin doctor please"],
        ["kul kitne paise lagenge visit ke",
         "jild wale doctor ki fees bata dein"],
    ),
    "service_information": (
        ["do you accept health insurance",
         "how do I collect my lab report",
         "can I pay by card at the clinic",
         "medicine counter facility hai kya yahan"],
        ["sehat card chalega yahan",
         "meri report kab milegi",
         "card se fees de sakte hain",
         "dawai ki dukaan hai clinic mein"],
    ),
    "location_information": (
        ["is there parking near the clinic",
         "how do I reach your clinic"],
        ["gaari khari karne ki jagah hai",
         "clinic tak kaise pohnchoon"],
    ),
    "greeting": (
        ["hello assalam o alaikum",
         "good morning I need some help"],
        ["salam jee kuch madad chahiye",
         "assalam o alaikum baat karni hai"],
    ),
    "human_assistance": (
        ["I want to complain about waiting so long",
         "this service is very bad connect me to staff",
         "I am angry nobody is listening"],
        ["shikayat karni hai bohat dair wait kiya",
         "service bohat kharab hai staff se baat karwao",
         "mujhe gussa aa raha hai koi sun nahi raha"],
    ),
    "emergency": (
        ["he fell down and is not responding",
         "severe pain in chest right now"],
        ["gir gaye hain hosh nahi aa raha",
         "seene mein shadeed dard hai abhi"],
    ),
    "other": (
        ["what is the weather like today",
         "tell me something interesting"],
        ["aaj mausam kaisa hai",
         "koi mazay ki baat sunao"],
    ),
}
for _label, (_en, _ru) in EXTRA_SEEDS.items():
    _old_en, _old_ru = SEEDS[_label]
    SEEDS[_label] = (_old_en + _en, _old_ru + _ru)

OPENERS = ["", "please ", "jee ", "hello, ", "excuse me, ", "assalam o alaikum, ", "acha jee, ", "sunain, "]
CLOSERS = ["", " please", " jee", " zara bata dein", " shukriya", " please bata dein"]
FILLERS = ["erm ", "uh ", "matlab ", "woh "]
# Simulated transcription noise: common mishearings / spelling drift.
NOISE = [
    ("appointment", "apointment"),
    ("doctor", "docter"),
    ("fees", "feez"),
    ("cancel", "cansel"),
    ("chahiye", "chaiye"),
    ("kar dein", "kardain"),
    ("bata dein", "batadein"),
    ("clinic", "klinik"),
    ("timings", "timingz"),
    ("checkup", "check up"),
]


def variants(text, rng):
    out = {text}
    for opener in OPENERS[1:]:
        out.add(opener + text)
    for closer in CLOSERS[1:]:
        out.add(text + closer)
    out.add(rng.choice(FILLERS) + text)
    out.add("please " + text + " please")
    for a, b in NOISE:
        if a in text:
            out.add(text.replace(a, b))
    # Capitalised / punctuated spoken form.
    out.add(text.capitalize() + "?")
    return sorted(out)


def language_of(text):
    urdu = ("hai", "hain", "kar", "dein", "chahiye", "mujhe", "meri", "mera",
            "kya", "kab", "kahan", "bata", "wala", "wali", "nahi", "bhi")
    words = set(re.findall(r"[a-z]+", text.lower()))
    return "Roman Urdu or mixed" if words & set(urdu) else "English"


def generate():
    rng = random.Random(SEED)
    rows = []
    for label, (english, urdu) in SEEDS.items():
        seeds = english + urdu
        order = list(range(len(seeds)))
        rng.shuffle(order)
        validation_families = set(order[:4])  # whole families held out
        for i, seed in enumerate(seeds):
            split = "validation" if i in validation_families else "train"
            for text in variants(seed, rng):
                rows.append({
                    "text": text,
                    "label": label,
                    "language": language_of(text),
                    "family": f"v4/{label}/{i}",
                    "split": split,
                })
    # Dedupe identical normalized text, keeping first.
    seen, unique = set(), []
    for row in sorted(rows, key=lambda r: r["split"] != "train"):
        key = " ".join(re.findall(r"\w+", row["text"].casefold()))
        tokens = frozenset(key.split())
        if key not in seen and tokens not in seen:
            seen.add(key)
            seen.add(tokens)
            unique.append(row)
    return unique


# Held-out v4 test: authored separately, never transformed, 20 per label.
TEST = {
    "book_appointment": [
        "reserve a visit for my twins", "my parents both need checkups this week",
        "book the earliest slot for my grandmother", "teen bachon ki booking karni hai",
        "meri khala ko dikhana hai time dein", "get my husband an appointment",
        "appointment chahiye mere chotay bhai ke liye", "book us in for saturday",
        "my neighbour asked me to book for her", "parson ke liye do number laga dein",
        "I would like a consultation for my son", "betay aur beti dono ka time rakh dein",
        "schedule a follow up for my mother", "nayi booking karni hai jee",
        "book a visit for the whole family", "mere walid sahab ka number lagwa dein",
        "can you fit my daughter in today", "aaj shaam bachay ko dikhana hai",
        "arrange an appointment for my sister", "behen ke liye bhi appointment chahiye",
    ],
    "check_appointment": [
        "confirm kar dein meri kal ki booking pakki hai",
        "which day did I book my visit for",
        "beti ki appointment kis doctor se hai bata dein",
        "am I booked for friday or saturday",
        "meri booking kis din ki thi yaad dila dein",
        "what date is my son appointment on",
        "check kar ke batao mera number kab ka hai",
        "is my mother visit still on for monday",
        "ammi ki appointment confirm hai ya nahi",
        "tell me when my daughter is supposed to come",
        "mere bete ki booking ki tafseel bata dein",
        "did my booking go through yesterday",
        "booking ho gayi thi meri confirm kar dein",
        "what is my appointment reference and time",
        "meri appointment ka waqt dobara bata dein",
        "who am I seeing on my next visit",
        "agli appointment kis ke paas hai meri",
        "check my wife appointment details please",
        "biwi ki appointment kab ki hai zara dekhein",
        "is there a booking under my name this week",
    ],
    "cancel_appointment": [
        "scratch my booking for tomorrow", "hum kal nahi aa sakenge cancel kar dein",
        "remove my father's name from the list", "meri kal wali booking khatam kar do",
        "cancel the twins appointments", "dono bachon ki booking cancel hai",
        "I have to cancel due to a family emergency", "majboori hai appointment cancel kar dein",
        "please cancel my evening slot", "shaam wala number cancel kar dein jee",
        "my wife cannot come cancel hers", "biwi ki appointment cancel karni paregi",
        "cancel everything we booked for monday", "monday ki saari bookings cancel kar dein",
        "drop the appointment I made yesterday", "kal jo booking ki thi wo rehne dein",
        "we changed our mind cancel please", "irada badal gaya hai cancel kar dein",
        "cancel my son and daughter visits", "betay beti dono ki cancel kar dein",
    ],
    "reschedule_appointment": [
        "push my visit to next monday", "meri booking haftay baad kar dein",
        "swap my morning slot for evening", "subah ki jagah shaam kar dein jee",
        "my daughter's appointment needs shifting", "beti ka din badal dein",
        "can we move both bookings a week later", "dono bookings ek hafta aage kar dein",
        "change my father's date to friday", "abu ki tareekh jumay ki kar dein",
        "I need the same doctor but another day", "doctor wohi chahiye din dusra kar dein",
        "reschedule due to school exams", "bachon ke imtihan hain date aage kar dein",
        "move my wife's visit to sunday", "biwi ki appointment itwar ko kar dein",
        "shift it by two days please", "do din aage kar dein booking",
        "tomorrow does not suit us another day please", "kal mushkil hai koi aur din dein",
    ],
    "doctor_availability": [
        "who is the earliest doctor tomorrow", "kal sab se pehle kaun doctor milega",
        "is the eye doctor in this week", "aankhon wala doctor is hafte hai kya",
        "any slot free for my twins", "judwa bachon ke liye time khali hai",
        "when does Dr Fatima sit", "doctor fatima kis din baithti hain",
        "is a lady doctor available sunday", "itwar ko lady doctor hongi kya",
        "free slots this evening please", "aaj shaam koi slot khali hai",
        "which specialist can see my father soonest", "abu ko jald kaun specialist dekhega",
        "dentist available hai kal", "is the dentist free on friday",
        "bachon wali doctor kab hongi", "when is the paediatrician available",
        "is waqt koi doctor khali hai", "any doctor free right now for my son",
    ],
    "doctor_information": [
        "introduce your doctors please", "apne doctors ka taaruf karwa dein",
        "who is the senior most doctor", "sab se senior doctor kaun hain",
        "experience of the eye specialist", "aankhon wale doctor ka tajurba bataein",
        "which doctor treats children best", "bachon ke liye behtareen doctor kaun hai",
        "doctor sahab ki degree kya hai", "what degrees does Dr Khan hold",
        "female doctors kitni hain yahan", "how many female doctors are there",
        "who should my grandmother see", "buzurg khala ke liye kaun sa doctor theek rahega",
        "dil wale doctor ka naam bataein", "name of the heart specialist please",
        "doctors ki list mil sakti hai", "can I get the doctors list",
        "naya doctor aaya hai kya", "has a new doctor joined recently",
    ],
    "specialty_information": [
        "list all your departments", "saaray departments bata dein",
        "is there a stomach department", "maiday ka shoba hai kya",
        "do you cover gynaecology", "aurton ke amraz ka department hai",
        "haddiyon ka department hai yahan", "is orthopaedics available here",
        "what about children's health section", "bachon ki sehat ka shoba hai",
        "naak kaan gala ka doctor hai", "naak kaan galay ka shoba maujood hai",
        "which fields do your doctors cover", "doctor kis kis field ke hain",
        "sugar ke mareezon ka shoba hai", "is there a diabetes department",
        "jild ke amraz ka alag shoba hai", "do you have a skin department",
        "specialties ki tafseel dein", "details of specialties please",
    ],
    "clinic_timings": [
        "clinic khulne band honay ke auqaat", "khulne ka waqt kya hai",
        "do you open before nine", "nau baje se pehle khul jata hai kya",
        "sunday timings bata dein", "what are sunday hours",
        "raat kitne baje tak khula hai", "till what hour do patients come",
        "jumay ko dopeher band hota hai", "friday afternoon closed or open",
        "subah ki shift kab shuru hoti hai", "when does morning shift start",
        "shaam ko kab band karte hain", "evening closing time please",
        "chuttiyon mein timings badal jate hain", "do timings change on holidays",
        "aakhri appointment kitne baje ki hoti hai", "last appointment time please",
        "abhi band to nahi ho gaya", "is the clinic still open now",
    ],
    "consultation_fees": [
        "charges for a child visit", "bachay ki fees kitni hogi",
        "what does the eye doctor charge", "nazar ke doctor ki fees kitni hoti hai",
        "family ke teen appointments ki fees", "total for three family appointments",
        "general doctor ki fees batao", "general physician fee please",
        "follow up visit ki fees bhi lagti hai", "follow up par dobara fees lagti hai",
        "senior doctor ke charges zyada hain kya", "senior doctor fee higher hai",
        "dental cleaning ke kitne paise", "cost of dental cleaning please",
        "pehli visit ki fees kitni hai", "first visit charges please",
        "discount milta hai buzurgon ko", "any discount for senior citizens",
        "fees cash deni hai ya card chalega", "card se payment ho jayegi fees ki",
    ],
    "service_information": [
        "do you offer vaccinations", "teekay lagane ki sahulat hai",
        "blood test lab hai andar", "is there a lab inside",
        "ultrasound hota hai yahan", "ultrasound facility available hai",
        "do you provide home nursing", "ghar par nurse bhej sakte hain",
        "pharmacy hai clinic ke andar", "is there a pharmacy inside",
        "x ray ki machine hai kya", "do you have x ray machine",
        "what health checks do you do", "kaun se health check hote hain",
        "emergency mein kya sahulat hai", "emergency facilities please",
        "bachon ke test hote hain yahan", "child lab tests available hain",
        "dressing ki sahulat hai", "do you do wound dressing",
    ],
    "location_information": [
        "exact address please", "mukammal pata bata dein",
        "parking hai gaari ke liye", "car parking available hai kya",
        "which main road are you on", "kis bari sarak par hai clinic",
        "qareeb mashhoor jagah konsi hai", "nearest landmark please",
        "bus se kaise aaon", "how to reach by bus",
        "lift hai ya seerhiyan chadhni hongi", "is there a lift in building",
        "wheelchair ke liye rasta hai", "wheelchair access hai kya",
        "clinic kis mohallay mein hai", "which neighbourhood is it in",
        "bahar board laga hai kya", "is there a signboard outside",
        "mujhe rasta samjha dein", "please guide me to the clinic",
    ],
    "greeting": [
        "salam jee main aa gaya", "hello medicare good morning",
        "assalam o alaikum doctor sahab", "hi there how is it going",
        "jee salam sunain", "good evening assalam o alaikum",
        "hello hello jee", "salam alaikum kya haal hai",
        "subah bakhair medicare", "aoa jee hazir hoon",
        "hello awaz theek aa rahi hai", "salam bhai jaan",
        "jee salaam arz hai", "hi good afternoon jee",
        "salam main bol raha tha", "hello can anyone hear me",
        "assalam o alaikum sun rahe hain", "jee hello salam",
        "good morning assalam o alaikum", "salam alaikum jee farmaiye",
    ],
    "human_assistance": [
        "banday se baat karwao jee", "get me a human operator",
        "staff wali baji ko phone dein", "connect to front desk please",
        "machine nahi insan chahiye", "I insist on a real person",
        "manager ko bulayein please", "call the manager please",
        "reception se baat karni hai", "transfer to reception desk",
        "kisi zimmedar banday se baat ho", "someone responsible please",
        "doctor ko message de dein mera", "pass my message to the doctor",
        "staff mujhe wapas call karein", "ask staff to call me back",
        "operator mila dein jee", "operator please connect me",
        "insani madad chahiye mujhe", "human help please not robot",
    ],
    "emergency": [
        "abu behosh ho gaye hain jaldi", "my husband collapsed just now",
        "bachay ko saans nahi aa raha", "baby is struggling to breathe",
        "seene mein dard aur paseena aa raha hai", "chest pain with sweating",
        "khoon beh raha hai band nahi ho raha", "bleeding will not stop",
        "ammi ko doray par rahe hain", "she is having seizures now",
        "zehar kha liya hai bachay ne", "child drank poison help",
        "dil ki dharkan bohat tez hai", "heart racing and feeling faint",
        "gir kar sar par chot lagi hai", "head injury after a fall",
        "saans phool raha hai bohat", "severe breathlessness right now",
        "mareez hosh mein nahi hai", "patient is not conscious",
    ],
    "other": [
        "barish hogi aaj kya", "will it rain today",
        "match kab shuru hoga", "when does the match start",
        "koi achi film batao", "suggest a good movie",
        "chai banani hai kaise", "how to make tea",
        "mobile ki battery jaldi khatam hoti hai", "phone battery drains fast",
        "nayi gaari konsi loon", "which car should I buy",
        "khana kahan se order karoon", "where to order food from",
        "parhai mein dil nahi lagta", "I cannot focus on studies",
        "neend nahi aati raat ko", "I cannot sleep at night",
        "dost se narazgi kaise khatam karoon", "how to end a fight with friend",
    ],
}


def main():
    rows = generate()
    test_rows = [
        {
            "text": text,
            "label": label,
            "language": language_of(text),
            "family": f"v4/{label}/test",
            "split": "test",
        }
        for label, texts in TEST.items()
        for text in texts
    ]
    for name, data in (("expansion_v4.csv", rows), ("fresh_test_v4.csv", test_rows)):
        with open(DATA / name, "w", newline="", encoding="utf8") as fh:
            writer = csv.DictWriter(
                fh, fieldnames=["text", "label", "language", "family", "split"]
            )
            writer.writeheader()
            writer.writerows(data)
        print(name, len(data))


if __name__ == "__main__":
    main()
