"""Clinic, staff, calls, learning lab and booking invariants."""

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
CREATE TABLE specialties (
 id serial PRIMARY KEY, name text UNIQUE NOT NULL, description text NOT NULL
);
CREATE TABLE doctors (
 id serial PRIMARY KEY, name text NOT NULL, specialty_id int NOT NULL REFERENCES specialties,
 qualifications text NOT NULL, experience int NOT NULL CHECK(experience>=0),
 fee int NOT NULL CHECK(fee>=0), duration int NOT NULL CHECK(duration BETWEEN 10 AND 120),
 schedule jsonb NOT NULL, leave_days jsonb NOT NULL DEFAULT '[]', active boolean NOT NULL DEFAULT true
);
CREATE TABLE patients (
 id serial PRIMARY KEY, name text NOT NULL, phone text NOT NULL, dob date NOT NULL,
 gender text, email text, address text, registered timestamptz NOT NULL DEFAULT now(),
 active boolean NOT NULL DEFAULT true, UNIQUE(phone,dob)
);
CREATE TABLE users (
 id serial PRIMARY KEY, username text UNIQUE NOT NULL, name text NOT NULL, password_hash text NOT NULL,
 role text NOT NULL CHECK(role IN ('Administrator','Receptionist','Doctor')),
 doctor_id int UNIQUE REFERENCES doctors, active boolean NOT NULL DEFAULT true,
 version int NOT NULL DEFAULT 0, CHECK ((role='Doctor')=(doctor_id IS NOT NULL))
);
CREATE TABLE audit (
 id serial PRIMARY KEY, actor text NOT NULL, action text NOT NULL, created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE services (
 id serial PRIMARY KEY, name text UNIQUE NOT NULL, description text NOT NULL, fee int NOT NULL CHECK(fee>=0)
);
CREATE TABLE faqs (
 id serial PRIMARY KEY, question text UNIQUE NOT NULL, answer text NOT NULL
);
CREATE TABLE calls (
 id uuid PRIMARY KEY, channel text NOT NULL, owner_id int REFERENCES users,
 started timestamptz NOT NULL DEFAULT now(), updated timestamptz NOT NULL DEFAULT now(),
 outcome text NOT NULL DEFAULT 'In progress', transcript jsonb NOT NULL DEFAULT '[]',
 state jsonb NOT NULL DEFAULT '{}', message text, escalated boolean NOT NULL DEFAULT false,
 resolved boolean NOT NULL DEFAULT false
);
CREATE TABLE appointments (
 id serial PRIMARY KEY, patient_id int NOT NULL REFERENCES patients,
 doctor_id int NOT NULL REFERENCES doctors, starts timestamptz NOT NULL, ends timestamptz NOT NULL,
 status text NOT NULL CHECK(status IN ('Booked','Confirmed','Completed','Cancelled','No-show')),
 source text NOT NULL CHECK(source IN ('Administrator','Receptionist','AI telephone','AI browser')),
 request_id uuid UNIQUE NOT NULL, call_id uuid REFERENCES calls, CHECK(ends>starts),
 EXCLUDE USING gist (int4range(doctor_id,doctor_id,'[]') WITH &&, tstzrange(starts,ends,'[)') WITH &&) WHERE(status!='Cancelled'),
 EXCLUDE USING gist (int4range(patient_id,patient_id,'[]') WITH &&, tstzrange(starts,ends,'[)') WITH &&) WHERE(status!='Cancelled')
);
CREATE INDEX visit_date ON appointments(starts);
CREATE INDEX visit_patient ON appointments(patient_id);
CREATE INDEX visit_doctor ON appointments(doctor_id);
CREATE TABLE predictions (
 id serial PRIMARY KEY, created timestamptz NOT NULL DEFAULT now(), utterance text NOT NULL,
 intent text NOT NULL, confidence real NOT NULL, model text NOT NULL, correction text, reviewed boolean DEFAULT false
);
CREATE FUNCTION guard_slot() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE d doctors; local_time timestamp; day_plan jsonb; first_min int; m int;
BEGIN
 IF NEW.status IN ('Completed','No-show','Cancelled') AND TG_OP='INSERT' AND NEW.starts<now() THEN
   RETURN NEW;
 END IF;
 IF TG_OP='UPDATE' AND (NEW.starts,NEW.ends,NEW.doctor_id,NEW.patient_id) IS NOT DISTINCT FROM
 (OLD.starts,OLD.ends,OLD.doctor_id,OLD.patient_id) THEN RETURN NEW; END IF;
 SELECT * INTO d FROM doctors WHERE id=NEW.doctor_id FOR UPDATE;
 PERFORM 1 FROM patients WHERE id=NEW.patient_id AND active FOR UPDATE;
 local_time := NEW.starts AT TIME ZONE 'Asia/Karachi';
 day_plan := d.schedule -> (extract(isodow FROM local_time)::int-1)::text;
 first_min := (day_plan->>0)::int;
 m := extract(hour from local_time)::int*60+extract(minute from local_time)::int;
 IF NOT FOUND OR NOT d.active OR NEW.starts<=clock_timestamp() OR day_plan IS NULL OR first_min IS NULL
 OR d.leave_days ? to_char(local_time,'YYYY-MM-DD') OR extract(second FROM local_time)!=0
 OR NEW.ends != NEW.starts + make_interval(mins=>d.duration)
 OR m<first_min OR m+d.duration>(day_plan->>1)::int OR mod(m-first_min,d.duration)<>0
 OR (m<(day_plan->>3)::int AND m+d.duration>(day_plan->>2)::int) THEN
 RAISE EXCEPTION 'Invalid appointment slot' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER validate_slot BEFORE INSERT OR UPDATE ON appointments FOR EACH ROW EXECUTE FUNCTION guard_slot();
""")


def downgrade():
    raise RuntimeError("Forward-only initial migration protects clinic data")
