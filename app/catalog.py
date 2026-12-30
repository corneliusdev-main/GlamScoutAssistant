"""Loads Glam Scout's shelf data and keeps a copy in memory.

Three things matter here:
  Pack     - a product, like "Sensationnel Ruwa 24 inch"
  Store    - a beauty supply store
  Sighting - "this pack was seen at this store, on this day, at this price"

Sightings come in two groups. Recent ones are from the last 90 days. Older ones
("before") are kept apart, because the pack may be long gone from that store.

Everything is read-only and already public on glamscoutapp.com.
"""

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger("catalog")

SUPABASE_URL = "https://keqtacowhagxjcdtgpvn.supabase.co"
# The publishable key: made to be public, and it can only read public rows.
SUPABASE_KEY = "sb_publishable_4LXZE9tVJoNfp6Db3cGR4w_11nXgTpz"

ROWS_PER_PAGE = 1000
KEEP_FOR_SECONDS = 15 * 60
ATLANTA = ZoneInfo("America/New_York")

CATEGORY_NAMES = {
    "braiding_hair": "Braiding hair", "crochet": "Crochet hair", "locs": "Locs",
    "bundles": "Bundles and weave", "closure_frontal": "Closures and frontals",
    "wig_lace_front": "Lace front wigs", "wig_full_lace": "Full lace wigs",
    "wig_headband": "Headband wigs", "wig_upart": "U-part wigs", "wig_other": "Wigs",
    "ponytail": "Ponytails", "edge_control": "Edge control", "hair_care": "Hair care",
    "wig_care": "Wig care", "lashes": "Lashes", "nails": "Nails", "makeup": "Makeup",
    "skin_care": "Skin care", "fragrance": "Fragrance",
    "tools_accessories": "Tools and accessories", "other": "More",
}


@dataclass
class Pack:
    key: str          # a short nickname like "p12", easier for Claude to copy than a long id
    id: str           # the real database id
    name: str
    brand: str
    line: str
    length: str
    category: str
    extra_words: str  # fiber and attributes, only used for searching
    colors: set = field(default_factory=set)       # noted in the last 90 days
    old_colors: set = field(default_factory=set)   # noted before that

    @property
    def title(self):
        # "Nu Locs 2X" in the Nu Locs line reads once, not "Nu Locs Nu Locs 2X".
        repeats_line = self.name.lower().startswith(self.line.lower())
        parts = [self.brand, "" if repeats_line else self.line, self.name]
        return " ".join(part for part in parts if part)


@dataclass
class Store:
    key: str          # "s3"
    id: str
    name: str
    kind: str         # "beauty supply", "salon", "boutique"...
    city: str
    address: str
    zip: str
    lat: float
    lng: float
    black_owned: bool
    female_owned: bool


@dataclass
class Sighting:
    pack: Pack
    store: Store
    price: float | None
    seen_at: datetime
    colors: list
    photo: str | None   # the end of the photo's web address
    before: bool = False   # True when nobody has seen it there in the last 90 days

    @property
    def seen_on(self):
        """The day in Atlanta, like "Dec 5". Older sightings add the year."""
        day = self.seen_at.astimezone(ATLANTA)
        return f"{day:%b} {day.day}, {day.year}" if self.before else f"{day:%b} {day.day}"


class Catalog:
    """Every pack, store and sighting, with quick ways to look them up."""

    def __init__(self, packs, stores, sightings, before):
        self.sightings = sightings   # the last 90 days
        self.before = before         # older than that
        self.packs = {pack.key: pack for pack in packs}
        self.stores = {store.key: store for store in stores}
        # A pack or store key -> its sightings. Every key starts with an empty list.
        self.sightings_of = {key: [] for key in self.packs}
        self.sightings_at = {key: [] for key in self.stores}
        self.before_of = {key: [] for key in self.packs}
        self.before_at = {key: [] for key in self.stores}
        for sighting in sightings:
            self.sightings_of[sighting.pack.key].append(sighting)
            self.sightings_at[sighting.store.key].append(sighting)
        for sighting in before:
            self.before_of[sighting.pack.key].append(sighting)
            self.before_at[sighting.store.key].append(sighting)

    def find_sighting(self, pack, store):
        """This pack at this store: the recent sighting, else the older one, else None."""
        for sighting in self.sightings_of[pack.key] + self.before_of[pack.key]:
            if sighting.store is store:
                return sighting
        return None


def build_catalog(product_rows, store_rows, sighting_rows, before_rows=()):
    """Turns raw database rows into a Catalog. No internet needed, so it's easy to test."""
    seen_products = {row["product_id"] for row in [*sighting_rows, *before_rows]}

    packs = {}
    for row in product_rows:
        if row["id"] not in seen_products:
            continue
        brand = (row.get("brands") or {}).get("name") or row.get("brand_name_raw") or ""
        extra = [row.get("fiber"), *(row.get("attributes") or [])]
        packs[row["id"]] = Pack(
            key=f"p{len(packs) + 1}", id=row["id"], name=row["name"], brand=brand,
            line=row.get("line") or "", length=row.get("length_label") or "",
            category=row["category"], extra_words=" ".join(word for word in extra if word),
        )

    stores = {}
    for row in store_rows:
        city = row.get("city") or ""
        stores[row["id"]] = Store(
            key=f"s{len(stores) + 1}", id=row["id"], name=_plain_store_name(row["name"], city),
            kind=(row.get("store_type") or "beauty_supply").replace("_", " "),
            city=city, address=row.get("address_line") or "", zip=row.get("zip") or "",
            lat=row["lat"], lng=row["lng"],
            black_owned=bool(row.get("black_owned")), female_owned=bool(row.get("female_owned")),
        )

    sightings = _build_sightings(sighting_rows, packs, stores)
    before = _build_sightings(before_rows, packs, stores, before=True)
    for sighting in sightings:
        sighting.pack.colors.update(sighting.colors)
    for sighting in before:
        sighting.pack.old_colors.update(sighting.colors)
    return Catalog(packs.values(), stores.values(), sightings, before)


def _build_sightings(rows, packs, stores, before=False):
    sightings = []
    for row in rows:
        pack, store = packs.get(row["product_id"]), stores.get(row["store_id"])
        if not pack or not store:
            continue
        price = row.get("price")
        sightings.append(Sighting(
            pack=pack, store=store, price=None if price is None else float(price),
            seen_at=datetime.fromisoformat(row["last_seen_at"]),
            colors=sorted({color.upper() for color in row.get("colors_seen") or []}),
            photo=_photo_path(row.get("photo_url")), before=before,
        ))
    return sightings


def _photo_path(url):
    """The part after "/sighting-photos/". The website uses it to show a small copy."""
    if not url or ".supabase.co/storage/v1/object/public/sighting-photos/" not in url:
        return None
    return url.split("/sighting-photos/")[1]


def _plain_store_name(name, city):
    """"Angie's Beauty Supply (Morrow)" in Morrow becomes "Angie's Beauty Supply"."""
    match = re.fullmatch(r"(.*?)\s*\(([^)]+)\)", name)
    return match.group(1) if match and match.group(2) == city else name


def _fetch_rows(query):
    """Every row of a query. Supabase sends at most 1,000 at a time, so ask page by page."""
    rows = []
    while True:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/{query}&limit={ROWS_PER_PAGE}&offset={len(rows)}",
            headers={"apikey": SUPABASE_KEY}, timeout=10,
        )
        response.raise_for_status()
        page = response.json()
        rows.extend(page)
        if len(page) < ROWS_PER_PAGE:
            return rows


def fetch_catalog():
    return build_catalog(
        product_rows=_fetch_rows("products?status=eq.approved&order=id&select=id,name,line,category,"
                                 "length_label,brand_name_raw,fiber,attributes,brands(name)"),
        store_rows=_fetch_rows("stores?order=id&select=id,name,store_type,city,address_line,zip,lat,lng,"
                               "black_owned,female_owned"),
        sighting_rows=_fetch_rows("current_availability?status=eq.available&order=store_id,product_id"
                                  "&select=product_id,store_id,price,last_seen_at,colors_seen,photo_url"),
        before_rows=_fetch_older_rows(),
    )


def _fetch_older_rows():
    """Sightings from over 90 days ago. They're an extra, so the assistant works without them."""
    try:
        return _fetch_rows("seen_before?order=store_id,product_id"
                           "&select=product_id,store_id,price,last_seen_at,colors_seen,photo_url")
    except requests.RequestException as error:
        log.warning("older sightings didn't load: %s", type(error).__name__)
        return []


_saved = None
_saved_at = 0.0
_lock = threading.Lock()


def current_catalog():
    """The saved copy, refreshed every 15 minutes. A failed refresh keeps the old copy."""
    global _saved, _saved_at
    with _lock:
        if _saved is None or time.monotonic() - _saved_at > KEEP_FOR_SECONDS:
            try:
                _saved = fetch_catalog()
            except requests.RequestException:
                if _saved is None:
                    raise
            _saved_at = time.monotonic()
        return _saved
