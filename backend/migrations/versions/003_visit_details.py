"""Store the purpose and reported age of a visit without rewriting older records."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""
    ALTER TABLE appointments
      ADD COLUMN visit_reason varchar(180),
      ADD COLUMN age_at_booking smallint CHECK (age_at_booking BETWEEN 0 AND 120);
    """)


def downgrade():
    raise RuntimeError("Preserve recorded visit details. This migration is forward-only.")
