"""Versioned carts, review snapshots and order receipts."""
from alembic import op

revision = "b2001"
down_revision = "b1001"

tables = {
    "carts": """
        owner uuid PRIMARY KEY REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 0,
        quantities jsonb NOT NULL DEFAULT '{}', restrictions jsonb NOT NULL DEFAULT '{}'
    """,
    "requests": """
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        key text NOT NULL, payload jsonb NOT NULL, result jsonb NOT NULL,
        PRIMARY KEY(owner, key)
    """,
    "orders": """
        order_id text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 1, placed_at timestamptz NOT NULL,
        cancelled_at timestamptz, quote jsonb NOT NULL,
        UNIQUE(owner, order_id)
    """,
    "events": """
        order_id text REFERENCES genie.orders ON DELETE CASCADE, event text NOT NULL,
        happened_at timestamptz NOT NULL, snapshot jsonb NOT NULL,
        PRIMARY KEY(order_id, event)
    """,
    "reviews": """
        id text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        purpose text NOT NULL, snapshot jsonb NOT NULL, expires_at timestamptz NOT NULL,
        challenge text, receipt jsonb
    """,
}


def upgrade():
    for name, columns in tables.items():
        op.execute(f"CREATE TABLE genie.{name} ({columns})")
        op.execute(f"ALTER TABLE genie.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON genie.{name} FROM PUBLIC")
    op.execute("CREATE INDEX order_history ON genie.orders(owner, placed_at DESC)")
    op.execute("CREATE INDEX review_owner ON genie.reviews(owner)")


def downgrade():
    for name in reversed(tables):
        op.execute(f"DROP TABLE genie.{name}")
