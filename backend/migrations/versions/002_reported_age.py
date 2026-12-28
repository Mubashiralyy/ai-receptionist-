"""Allow age-only registration without changing existing birthdays."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
    ALTER TABLE patients
      ALTER COLUMN dob DROP NOT NULL,
      ADD COLUMN reported_age smallint CHECK (reported_age BETWEEN 0 AND 120),
      ADD COLUMN age_on date,
      ADD CONSTRAINT patient_age_source CHECK (
        (dob IS NOT NULL AND reported_age IS NULL AND age_on IS NULL)
        OR (dob IS NULL AND reported_age IS NOT NULL AND age_on IS NOT NULL)
      );
    CREATE INDEX visits_by_call ON appointments(call_id) WHERE call_id IS NOT NULL;
    ALTER TABLE appointments ADD COLUMN voice_reference integer UNIQUE
      CHECK (voice_reference BETWEEN 100000000 AND 999999999);
    """)


def downgrade():
    raise RuntimeError("Keep age-only records intact. This migration is forward-only.")
