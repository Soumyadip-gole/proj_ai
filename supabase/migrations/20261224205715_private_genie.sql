-- Fresh project baseline exported from the application Alembic chain through b4001.
-- All application objects, including revision metadata, stay in the private schema.
CREATE SCHEMA genie;
REVOKE ALL ON SCHEMA genie FROM PUBLIC;

CREATE TABLE genie.alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 8733b7701274



REVOKE ALL ON SCHEMA genie FROM PUBLIC;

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
        );

CREATE INDEX restaurants_city ON genie.restaurants(city);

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
        );

CREATE INDEX dishes_menu ON genie.dishes(restaurant_id, id);

ALTER TABLE genie.restaurants ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.restaurants FROM PUBLIC;

ALTER TABLE genie.dishes ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.dishes FROM PUBLIC;

INSERT INTO genie.alembic_version (version_num) VALUES ('8733b7701274') RETURNING version_num;

-- Running upgrade 8733b7701274 -> b1001

CREATE TABLE genie.users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        provider_id uuid UNIQUE
    );

ALTER TABLE genie.users ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.users FROM PUBLIC;

CREATE TABLE genie.profiles (
        owner uuid PRIMARY KEY REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 1,
        city text NOT NULL, diet text NOT NULL, allergens text[] NOT NULL,
        budget integer CHECK (budget > 0), address text NOT NULL,
        lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
        lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180)
    );

ALTER TABLE genie.profiles ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.profiles FROM PUBLIC;

CREATE TABLE genie.sessions (
        digest text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        scope text NOT NULL CHECK (scope IN ('eval','web','internal')),
        expires_at timestamptz NOT NULL,
        parent text REFERENCES genie.sessions ON DELETE CASCADE
    );

ALTER TABLE genie.sessions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.sessions FROM PUBLIC;

CREATE TABLE genie.throttle (source text PRIMARY KEY, bucket timestamptz NOT NULL, hits integer NOT NULL);

ALTER TABLE genie.throttle ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.throttle FROM PUBLIC;

CREATE INDEX session_owner ON genie.sessions(owner);

UPDATE genie.alembic_version SET version_num='b1001' WHERE version_num = '8733b7701274';

-- Running upgrade b1001 -> b2001

CREATE TABLE genie.carts (
        owner uuid PRIMARY KEY REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 0,
        quantities jsonb NOT NULL DEFAULT '{}', restrictions jsonb NOT NULL DEFAULT '{}'
    );

ALTER TABLE genie.carts ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.carts FROM PUBLIC;

CREATE TABLE genie.requests (
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        key text NOT NULL, payload jsonb NOT NULL, result jsonb NOT NULL,
        PRIMARY KEY(owner, key)
    );

ALTER TABLE genie.requests ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.requests FROM PUBLIC;

CREATE TABLE genie.orders (
        order_id text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        version bigint NOT NULL DEFAULT 1, placed_at timestamptz NOT NULL,
        cancelled_at timestamptz, quote jsonb NOT NULL,
        UNIQUE(owner, order_id)
    );

ALTER TABLE genie.orders ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.orders FROM PUBLIC;

CREATE TABLE genie.events (
        order_id text REFERENCES genie.orders ON DELETE CASCADE, event text NOT NULL,
        happened_at timestamptz NOT NULL, snapshot jsonb NOT NULL,
        PRIMARY KEY(order_id, event)
    );

ALTER TABLE genie.events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.events FROM PUBLIC;

CREATE TABLE genie.reviews (
        id text PRIMARY KEY, owner uuid NOT NULL REFERENCES genie.users ON DELETE CASCADE,
        purpose text NOT NULL, snapshot jsonb NOT NULL, expires_at timestamptz NOT NULL,
        challenge text, receipt jsonb
    );

ALTER TABLE genie.reviews ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.reviews FROM PUBLIC;

CREATE INDEX order_history ON genie.orders(owner, placed_at DESC);

CREATE INDEX review_owner ON genie.reviews(owner);

UPDATE genie.alembic_version SET version_num='b2001' WHERE version_num = 'b1001';

-- Running upgrade b2001 -> b4001

CREATE TABLE genie.turns (
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        id text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner,id)
    );

ALTER TABLE genie.turns ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.turns FROM PUBLIC;

CREATE TABLE genie.actions (
        owner uuid REFERENCES genie.users ON DELETE CASCADE,
        id text NOT NULL, stage text NOT NULL, tool text NOT NULL,
        params jsonb NOT NULL, shown jsonb NOT NULL,
        expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '5 minutes',
        event_id text, approved boolean, response jsonb, PRIMARY KEY(owner,id)
    );

ALTER TABLE genie.actions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.actions FROM PUBLIC;

CREATE TABLE genie.contexts (
        owner uuid REFERENCES genie.users ON DELETE CASCADE, conversation text NOT NULL,
        rules jsonb NOT NULL, expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '30 minutes',
        PRIMARY KEY(owner,conversation)
    );

ALTER TABLE genie.contexts ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON genie.contexts FROM PUBLIC;

CREATE INDEX recent_turns ON genie.turns(owner,created_at);

UPDATE genie.alembic_version SET version_num='b4001' WHERE version_num = 'b2001';

ALTER TABLE genie.alembic_version ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA genie FROM PUBLIC;
DO $private$
DECLARE
    client_role text;
BEGIN
    FOREACH client_role IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = client_role) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA genie FROM %I', client_role);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA genie FROM %I', client_role);
        END IF;
    END LOOP;
END
$private$;
