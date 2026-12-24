"""Create the server-only food catalog."""

from alembic import op

revision = "8733b7701274"
down_revision = None


def upgrade():
    op.execute("CREATE SCHEMA genie")
    op.execute("REVOKE ALL ON SCHEMA genie FROM PUBLIC")
    op.execute("""
        CREATE TABLE genie.restaurants (
            id text PRIMARY KEY,
            name text NOT NULL,
            city text NOT NULL,
            cuisine text NOT NULL,
            lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
            lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180),
            rating numeric(2,1) NOT NULL CHECK (rating BETWEEN 0 AND 5),
            is_open boolean NOT NULL,
            price_band smallint NOT NULL CHECK (price_band BETWEEN 1 AND 4)
        )
    """)
    op.execute("CREATE INDEX restaurants_city ON genie.restaurants(city)")
    op.execute("""
        CREATE TABLE genie.dishes (
            id text PRIMARY KEY,
            restaurant_id text NOT NULL REFERENCES genie.restaurants(id),
            name text NOT NULL,
            veg_type text NOT NULL CHECK (veg_type IN ('veg','egg','nonveg')),
            jain_friendly boolean NOT NULL,
            spice_level smallint NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
            allergens text[] NOT NULL CHECK (array_position(allergens, NULL) IS NULL),
            price integer NOT NULL CHECK (price > 0),
            prep_minutes integer NOT NULL CHECK (prep_minutes > 0),
            rating numeric(2,1) NOT NULL CHECK (rating BETWEEN 0 AND 5),
            CHECK (NOT jain_friendly OR veg_type = 'veg')
        )
    """)
    op.execute("CREATE INDEX dishes_menu ON genie.dishes(restaurant_id, id)")
    for table in ("restaurants", "dishes"):
        op.execute(f"ALTER TABLE genie.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON genie.{table} FROM PUBLIC")


def downgrade():
    op.execute("DROP TABLE genie.dishes")
    op.execute("DROP TABLE genie.restaurants")
    op.execute("DROP SCHEMA genie")
