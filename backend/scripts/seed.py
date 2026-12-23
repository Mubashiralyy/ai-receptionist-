"""Deterministic synthetic records. Never clears or merges into existing records."""

from datetime import date, timedelta, datetime, time
from random import Random
import json
from uuid import uuid4

from backend.app.database import Session, ROOT, TZ, now, one, rows, audit

SPECIALTIES = [
    ("General Medicine", "Routine adult consultations and checkups"),
    ("Cardiology", "Heart and cardiovascular consultations"),
    ("Dermatology", "Skin, hair and nail consultations"),
    ("Paediatrics", "Care for children and adolescents"),
    ("Orthopaedics", "Bone and joint appointments"),
    ("Gynaecology", "Women's health consultations"),
    ("Dentistry", "Dental and oral care"),
    ("Ophthalmology", "Eye consultations and vision checks"),
]
DOCTORS = [
    ("Ayesha Malik", 1, "MBBS, FCPS", 12, 1800),
    ("Hassan Raza", 2, "MBBS, FCPS Cardiology", 17, 3200),
    ("Sana Tariq", 3, "MBBS, MCPS", 9, 2500),
    ("Omar Farooq", 4, "MBBS, FCPS", 14, 2300),
    ("Bilal Ahmed", 5, "MBBS, MS", 16, 2700),
    ("Zara Hussain", 6, "MBBS, FCPS", 11, 2600),
    ("Noor Ali", 7, "BDS, MDS", 8, 1800),
    ("Hamza Khan", 8, "MBBS, FRCS", 19, 3000),
    ("Mariam Iqbal", 1, "MBBS, MD", 7, 1600),
    ("Usman Shah", 2, "MBBS, MD", 10, 2800),
    ("Hira Siddiqui", 4, "MBBS, DCH", 9, 2000),
    ("Saad Mir", 3, "MBBS, FCPS", 13, 2700),
]
SERVICES = [
    ("ECG", 1300, "Resting electrocardiogram"),
    ("Echocardiogram", 4800, "Cardiac ultrasound"),
    ("Blood pressure check", 250, "Nurse station measurement"),
    ("Complete blood count", 850, "CBC laboratory test"),
    ("Blood glucose", 450, "Glucose laboratory test"),
    ("Lipid profile", 1900, "Cholesterol panel"),
    ("Ultrasound", 3200, "Scheduled diagnostic imaging"),
    ("X-ray", 1500, "Single view radiography"),
    ("Dental scaling", 3500, "Dental cleaning"),
    ("Dental filling", 3000, "Single tooth filling"),
    ("Eye examination", 1200, "Vision assessment"),
    ("Refraction", 950, "Glasses prescription assessment"),
    ("Child growth review", 1200, "Paediatric growth measurements"),
    ("Antenatal visit", 2200, "Scheduled maternity appointment"),
    ("Skin assessment", 2000, "Dermatology review"),
    ("Physiotherapy", 1800, "Individual rehabilitation session"),
    ("Annual checkup", 5500, "Preventive clinic package"),
    ("Nutrition session", 1500, "Dietitian appointment"),
]


def seed(db):
    if any(
        one(db, f"SELECT 1 FROM {t} LIMIT 1")
        for t in ["specialties", "patients", "calls", "faqs", "services"]
    ):
        print("Existing records found. Seed skipped.")
        return
    rng = Random(42)
    specs = [
        one(
            db,
            "insert into specialties(name,description) values(:n,:s) returning id",
            n=n,
            s=s,
        )["id"]
        for n, s in SPECIALTIES
    ]
    doctors = []
    for i, (n, s, q, e, f) in enumerate(DOCTORS):
        schedule = {
            str(day): [540 + (i % 3) * 60, 1080, 780, 840]
            for day in range(6)
            if day != 5 or i % 4 != 2
        }
        doctors.append(
            one(
                db,
                "insert into doctors(name,specialty_id,qualifications,experience,fee,duration,schedule) values(:n,:s,:q,:e,:f,30,:w) returning id,schedule",
                n=n,
                s=specs[s - 1],
                q=q,
                e=e,
                f=f,
                w=json.dumps(schedule),
            )
        )
    for n, f, s in SERVICES:
        rows(
            db,
            "insert into services(name,fee,description) values(:n,:f,:s) returning id",
            n=n,
            f=f,
            s=s,
        )
    for line in (
        (ROOT / "rag/documents/faq.txt").read_text(encoding="utf8").splitlines()
    ):
        q, a = line.split("|")
        rows(
            db, "insert into faqs(question,answer) values(:q,:a) returning id", q=q, a=a
        )
    patients = []
    for i in range(84):
        name = (
            "Areeba Salman Nadia Fahad Mahnoor Ahsan Amna Zeeshan Eman Rayyan Zainab Waleed".split()[
                i % 12
            ]
            + " "
            + "Khan Sheikh Iqbal Qureshi Mirza Ahmed Akram".split()[i // 12]
        )
        patients.append(
            one(
                db,
                "insert into patients(name,phone,dob,registered) values(:n,:p,:b,:r) returning id",
                n=name,
                p=f"+92300000{i:04}",
                b=date(1960 + i % 45, i % 12 + 1, 1 + i % 27),
                r=now() - timedelta(days=40 + i),
            )["id"]
        )
    for offset in range(-30, 8):
        day = now().date() + timedelta(days=offset)
        if day.weekday() == 6:
            continue
        count = rng.randint(7, 20)
        for i, p in enumerate(rng.sample(patients, count)):
            d = doctors[i % 12]
            plan = d["schedule"].get(str(day.weekday()))
            if not plan:
                continue
            mins = plan[0] + (i % 4) * 30 if i < 12 else 840 + (i % 6) * 30
            start = datetime.combine(day, time(), TZ) + timedelta(minutes=mins)
            status = (
                rng.choice(["Completed"] * 7 + ["No-show", "Cancelled"])
                if start <= now()
                else rng.choice(["Booked", "Confirmed", "Confirmed"])
            )
            source = rng.choice(["Administrator", "Receptionist"])
            one(
                db,
                "insert into appointments(patient_id,doctor_id,starts,ends,source,status,request_id) values(:p,:d,:s,:e,:src,:st,:r) returning id",
                p=p,
                d=d["id"],
                s=start,
                e=start + timedelta(minutes=30),
                src=source,
                st=status,
                r=uuid4(),
            )
    audit(db, "Setup", "Clinic records imported")


if __name__ == "__main__":
    with Session.begin() as db:
        seed(db)
