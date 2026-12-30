"""A tiny made-up catalog, so tests are fast and never touch the internet."""

import pytest

from app.catalog import build_catalog


def product(id, name, category, length=None, brand="Sensationnel", line=None, **extra):
    return {"id": id, "name": name, "category": category, "length_label": length,
            "brands": {"name": brand}, "line": line, **extra}


def store(id, name, city, lat, lng, zip="", black_owned=False, kind="beauty_supply"):
    return {"id": id, "name": name, "city": city, "lat": lat, "lng": lng, "zip": zip,
            "address_line": "1 Test St", "store_type": kind, "black_owned": black_owned}


def seen(product_id, store_id, price, day, colors=(), photo=None):
    return {"product_id": product_id, "store_id": store_id, "price": price,
            "last_seen_at": f"{day}T18:00:00+00:00", "colors_seen": list(colors), "photo_url": photo}


@pytest.fixture
def catalog():
    return build_catalog(
        product_rows=[
            product("ruwa", "Ruwa Pre-Stretched Braid", "braiding_hair", '24"'),
            product("curl", "French Curl", "braiding_hair", '22"', brand="Freetress"),
            product("edge", "Edge Booster", "edge_control", brand="Style Factor"),
            product("wave", "Water Wave", "crochet", '22"', brand="Freetress", line="Braid"),
            product("spray", "Braid Sheen Spray", "hair_care", brand="African Pride"),
            product("lace", "Glueless Lace Wig", "wig_lace_front"),
            product("never", "Never Seen Wig", "wig_other"),
            product("yanky", "Yanky Twist", "crochet", '12"', brand="Freetress"),
        ],
        store_rows=[
            store("dec", "Decatur Beauty (Decatur)", "Decatur", 33.774, -84.296, "30030", black_owned=True),
            store("mar", "Marietta Beauty", "Marietta", 33.952, -84.549, "30060"),
            store("tuc", "Tucker Beauty", "Tucker", 33.854, -84.217, "30084", kind="salon"),
        ],
        sighting_rows=[
            seen("ruwa", "dec", 7.99, "2026-12-05", ["1b", "27"],
                 "https://test.supabase.co/storage/v1/object/public/sighting-photos/a/b.jpg"),
            seen("ruwa", "mar", 5.99, "2026-12-01", ["1"]),
            seen("curl", "mar", 9.99, "2026-11-20", ["613"]),
            seen("edge", "tuc", None, "2026-12-03"),
            seen("wave", "tuc", 7.99, "2026-12-02"),
            seen("spray", "tuc", 4.99, "2026-12-02"),
            seen("lace", "tuc", 64.99, "2026-12-02"),
        ],
        before_rows=[   # over 90 days ago
            seen("yanky", "dec", 14.99, "2026-08-29", ["PURPLE"]),
            seen("yanky", "tuc", None, "2026-08-20"),
            seen("ruwa", "tuc", 2.99, "2026-08-20", ["613"]),
        ],
    )
