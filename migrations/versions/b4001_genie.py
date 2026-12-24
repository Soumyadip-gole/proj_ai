"""Separate browser decisions, replay protection and scoped request filters."""
from alembic import op

revision = "b4001"
down_revision = "b2001"

tables = {
    "turns": """
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        id text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner,id)
    """,
    "actions": """
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        id text NOT NULL, stage text NOT NULL, tool text NOT NULL,
        params jsonb NOT NULL, shown jsonb NOT NULL,
        expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '5 minutes',
        event_id text, approved boolean, response jsonb, PRIMARY KEY(owner,id)
    """,
    "contexts": """
        owner uuid REFERENCES genie.users ON DELETE CASCADE, conversation text NOT NULL,
        rules jsonb NOT NULL, expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '30 minutes',
        PRIMARY KEY(owner,conversation)
    """,
}


def upgrade():
    for table, columns in tables.items():
        op.execute(f"CREATE TABLE genie.{table} ({columns})")
        op.execute(f"ALTER TABLE genie.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON genie.{table} FROM PUBLIC")
    op.execute("CREATE INDEX recent_turns ON genie.turns(owner,created_at)")


def downgrade():
    for table in reversed(tables):
        op.execute(f"DROP TABLE genie.{table}")
