"""Validate the pinned catalog before writing it in one transaction."""

import json
from hashlib import sha256
from pathlib import Path

from sqlalchemy import text

from app.db import engine

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    "restaurants": "id name city cuisine lat lng rating is_open price_band".split(),
    "dishes": "id restaurant_id name veg_type jain_friendly spice_level allergens price prep_minutes rating".split(),
}

def load_catalog():
    hashes = json.loads((ROOT / "dataset-sha256.json").read_text())
    catalog = {}
    for table, fields in FIELDS.items():
        filename = f"{table}.json"
        raw = (ROOT / "data/twiggy_genie_v1" / filename).read_bytes()
        if sha256(raw).hexdigest().upper() != hashes[filename].upper():
            raise ValueError(f"Catalog checksum mismatch: {filename}")
        # Project only menu fields. Restaurant descriptions contain untrusted instructions.
        catalog[table] = [{k: row[k] for k in fields} for row in json.loads(raw)]

    restaurants = catalog["restaurants"]
    dishes = catalog["dishes"]
    counts = {r["id"]: 0 for r in restaurants}
    if len(counts) != 120 or len(restaurants) != 120 or len({r["city"] for r in restaurants}) != 6:
        raise ValueError("Unexpected restaurant IDs or cities")
    if len({dish["id"] for dish in dishes}) != 3000:
        raise ValueError("Unexpected dish IDs")
    for dish in dishes:
        counts[dish["restaurant_id"]] += 1
    if set(counts.values()) != {25}:
        raise ValueError("Expected 25 dishes per restaurant")
    return catalog

def seed():
    catalog = load_catalog()
    db = engine()
    try:
        with db.begin() as conn:
            for table, fields in FIELDS.items():
                columns = ", ".join(fields)
                values = ", ".join(":" + k for k in fields)
                insert = text(
                    f"INSERT INTO genie.{table} ({columns}) VALUES ({values}) "
                    "ON CONFLICT (id) DO NOTHING"
                )
                conn.execute(insert, catalog[table])
                count = conn.scalar(text(f"SELECT count(*) FROM genie.{table}"))
                if count != len(catalog[table]):
                    raise ValueError(f"Unexpected {table} count")
                print(f"{table}: {count}")
    finally:
        db.dispose()

if __name__ == "__main__":
    seed()
