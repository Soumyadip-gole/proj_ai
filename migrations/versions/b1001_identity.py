"""Owner-scoped profiles and short-lived sessions in the private schema."""
from alembic import op

revision = "b1001"
down_revision = "8733b7701274"

tables = {
    "users": """
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        provider_id uuid UNIQUE
    """,
    "profiles": """
        owner uuid PRIMARY KEY REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 1,
        city text NOT NULL, diet text NOT NULL, allergens text[] NOT NULL,
        budget integer CHECK (budget > 0), address text NOT NULL,
        lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
        lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180)
    """,
    "sessions": """
        digest text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        scope text NOT NULL CHECK (scope IN ('eval','web','internal')),
        expires_at timestamptz NOT NULL,
        parent text REFERENCES genie.sessions ON DELETE CASCADE
    """,
    "throttle": "source text PRIMARY KEY, bucket timestamptz NOT NULL, hits integer NOT NULL",
}


def upgrade():
    for name, columns in tables.items():
        op.execute(f"CREATE TABLE genie.{name} ({columns})")
        op.execute(f"ALTER TABLE genie.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON genie.{name} FROM PUBLIC")
    op.execute("CREATE INDEX session_owner ON genie.sessions(owner)")


def downgrade():
    for name in reversed(tables):
        op.execute(f"DROP TABLE genie.{name}")
