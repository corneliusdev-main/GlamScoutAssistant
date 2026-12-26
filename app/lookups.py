"""The three lookups Claude is allowed to use. All of them only read.

Each one takes the catalog plus simple values and returns a plain dictionary,
so you can run and test them without any AI.
"""

import math

from app.search import color_codes, search, split_words

NEARBY_MILES = 10
MOST_PACKS = 8
MOST_STORES = 8
STORES_PER_PACK = 3   # in search results; stores_with_pack lists more


def miles_between(lat1, lng1, lat2, lng2):
    """Straight-line miles between two points on Earth (the haversine formula)."""
    lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 3959 * 2 * math.asin(math.sqrt(a))


def find_center(catalog, place):
    """The middle of our stores in a city or ZIP code, or None if we have none there."""
    wanted = place.lower().replace(", ga", "").strip()
    there = [s for s in catalog.stores.values() if wanted in (s.city.lower(), s.zip)]
    if not there:
        return None
    return sum(s.lat for s in there) / len(there), sum(s.lng for s in there) / len(there)


def _unknown_place(catalog, place):
    cities = sorted({store.city for store in catalog.stores.values() if store.city})
    return {"error": f"No stores listed in {place!r}. Use the closest of these cities instead.",
            "cities": cities}


def _distance(center, store):
    return miles_between(*center, store.lat, store.lng)


def search_packs(catalog, words, near=None, max_price=None):
    """Packs that match a shopper's words, optionally near a place or under a price.

    Each pack comes with its best 3 stores: the ones where the shopper's color was
    noted, then the closest (with a place) or the cheapest (without one).
    """
    center = find_center(catalog, near) if near else None
    if near and center is None:
        return _unknown_place(catalog, near)

    codes = color_codes(words)

    def best_first(sighting):
        noted = codes & {word for color in sighting.colors for word in split_words(color)}
        price = math.inf if sighting.price is None else sighting.price
        return (not noted, _distance(center, sighting.store) if center else price, price)

    matches, exact = search(catalog, words)
    packs, left_out_no_price = [], 0
    for pack in matches:
        sightings = catalog.sightings_of[pack.key]
        if center:
            sightings = [s for s in sightings if _distance(center, s.store) <= NEARBY_MILES]
        if max_price is not None and sightings:
            affordable = [s for s in sightings if s.price is not None and s.price <= max_price]
            if not affordable and any(s.price is None for s in sightings):
                left_out_no_price += 1
            sightings = affordable
        if not sightings:
            continue
        prices = [s.price for s in sightings if s.price is not None]
        packs.append({
            "pack": pack.key, "title": pack.title, "length": pack.length,
            "stores": len(sightings), "lowest_price": min(prices) if prices else None,
            "seen_at": [_seen_at(s, center) for s in sorted(sightings, key=best_first)[:STORES_PER_PACK]],
        })

    result = {"matches_every_word": exact, "total_found": len(packs), "packs": packs[:MOST_PACKS]}
    if left_out_no_price:
        result["left_out_because_no_price_was_recorded"] = left_out_no_price
    return result


def _seen_at(sighting, center):
    row = {
        "store": sighting.store.key, "name": sighting.store.name, "city": sighting.store.city,
        "price": sighting.price, "last_seen": sighting.seen_on, "colors_seen": sighting.colors[:30],
    }
    if center:
        row["miles_from_place"] = round(_distance(center, sighting.store), 1)
    return row


def stores_with_pack(catalog, pack, near=None):
    """Stores where a pack has been seen: closest first with a place, else newest first."""
    if pack not in catalog.packs:
        return {"error": f"No pack called {pack!r}. Use a pack value from search_packs."}
    center = find_center(catalog, near) if near else None
    if near and center is None:
        return _unknown_place(catalog, near)

    sightings = sorted(catalog.sightings_of[pack], key=lambda s: s.seen_at, reverse=True)
    if center:
        sightings.sort(key=lambda s: _distance(center, s.store))

    stores = [_seen_at(sighting, center) for sighting in sightings[:MOST_STORES]]
    return {"title": catalog.packs[pack].title, "total_found": len(sightings), "stores": stores}


def find_stores(catalog, near=None, name=None, black_owned=False):
    """Beauty supply stores by place, name or Black-owned."""
    center = find_center(catalog, near) if near else None
    if near and center is None:
        return _unknown_place(catalog, near)

    stores = list(catalog.stores.values())
    if name:
        wanted = split_words(name)
        stores = [s for s in stores if all(word in split_words(s.name) for word in wanted)]
    if black_owned:
        stores = [s for s in stores if s.black_owned]
    if center:
        stores = [s for s in stores if _distance(center, s) <= NEARBY_MILES]
        stores.sort(key=lambda s: _distance(center, s))
    else:
        stores.sort(key=lambda s: -len(catalog.sightings_at.get(s.key, [])))

    rows = []
    for store in stores[:MOST_STORES]:
        row = {"store": store.key, "name": store.name, "kind": store.kind, "address": store.address, "city": store.city,
               "black_owned": store.black_owned,
               "packs_seen": len(catalog.sightings_at.get(store.key, []))}
        if center:
            row["miles_from_place"] = round(_distance(center, store), 1)
        rows.append(row)
    return {"total_found": len(stores), "stores": rows}
