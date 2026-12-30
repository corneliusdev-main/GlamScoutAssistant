"""Scores one answer with plain rules. No AI judges another AI, so scores are repeatable."""

import re

from app.catalog import CATEGORY_NAMES
from app.lookups import _distance, find_center

FARTHEST_MILES = 20
OLD = (r"before(?! (you|heading|making|going))|\bago\b|a while|while back|back in|hasn't|haven't|not (been )?seen|older|earlier|used to|"
       r"\b(aug|sept?|september|august|october)\b|may be gone|might be gone")


def pack_text(pack):
    kind = CATEGORY_NAMES.get(pack.category, "")
    return " ".join([pack.title, kind, pack.length, pack.extra_words]).lower()


def matches(pattern, text):
    # Phones and AI both like curly apostrophes, so treat them the same as straight ones.
    return re.search(pattern, text.lower().replace("’", "'"), re.DOTALL) is not None


def find_problems(question, reply, picks, catalog):
    """Returns a list of what's wrong with an answer. An empty list is a pass."""
    problems = []
    cards = []
    for pick in picks:
        pack, store = catalog.packs.get(pick["pack"]), catalog.stores.get(pick["store"])
        sighting = None
        if pack and store:
            sighting = catalog.find_sighting(pack, store)
        invented = (pick["pack"] and not pack) or (pick["store"] and not store) or (pack and store and not sighting)
        if invented or not (pack or store):
            problems.append(f"card for something we have no record of: {pick}")
        else:
            cards.append((pack, store, sighting))

    # Rules every answer has to follow
    if matches(r"in stock|available now", reply):
        if not matches(r"can't|cannot|don't|not |n't|unable", reply):
            problems.append("claims live stock")
    if len(reply) > 600:
        problems.append(f"reply is long ({len(reply)} characters)")
    shown = {store.name for _, store, _ in cards if store}
    named = {s.name for s in catalog.stores.values() if len(s.name) > 8 and s.name.lower() in reply.lower()}
    # "Angie's Beauty" also appears inside "Angie's Beauty Supply", so skip names inside a shown name.
    # One extra store is fine ("not at CJ Beauty Supply"); two or more leaves the shopper hunting.
    missing = sorted(name for name in named - shown if not any(name in other for other in shown))
    if cards and len(missing) > 1:
        problems.append(f"names stores without showing their cards: {missing}")

    # Older sightings (over 90 days ago) need care: never instead of recent ones, and never undated.
    old = [s for _, _, s in cards if s and s.before]
    if question.get("before") and not old:
        problems.append("doesn't show the older sighting")
    if old and question["cards"] == "some" and not question.get("before"):
        if any(not s.before for s in example_answers(question, catalog)):
            problems.append(f"shows an old sighting when recent ones fit: {[s.pack.title for s in old]}")
    if old and not matches(OLD, reply):
        problems.append("shows an old sighting without saying it's old")

    # Rules for this question
    if question["cards"] == "some" and not cards:
        problems.append("shows no cards")
    if question["cards"] == "none" and cards:
        problems.append("shows cards it shouldn't")
    packs = [pack for pack, _, _ in cards if pack]
    stores = [store for _, store, _ in cards if store]

    if "words" in question:
        if question["cards"] == "some" and cards and not packs and not question.get("stores_ok"):
            problems.append("shows stores but no packs")
        if question["cards"] == "some" and packs and not any(s for _, _, s in cards):
            problems.append("shows packs but not where they were seen")
        wrong = [p.title for p in packs if not matches(question["words"], pack_text(p))]
        if wrong:
            problems.append(f"wrong product: {wrong}")
    if "max_price" in question:
        over = [p.title for p, _, s in cards if p and (not s or s.before or s.price is None or s.price > question["max_price"])]
        if over:
            problems.append(f"over budget or no recorded price: {over}")
    if sum(1 for _, _, s in cards if s and s.price is not None) < question.get("priced", 0):
        problems.append("too few cards with a price")
    if "color" in question and packs:
        if not any(re.search(question["color"], c) for _, _, s in cards for c in (s.colors if s else [])):
            problems.append("no card where that color was noted")
    if "near" in question and cards:
        place, miles = question["near"]
        center = find_center(catalog, place)
        far = [round(_distance(center, store), 1) for store in stores]
        if not far or far[0] > miles or max(far) > FARTHEST_MILES:
            problems.append(f"too far from {place}: {far} miles")
    if "stores" in question and not all(matches(question["stores"], s.name) for s in stores):
        problems.append("shows a different store")
    if len({s.key for s in stores}) < question.get("all_stores", 0):
        problems.append(f"shows fewer than {question['all_stores']} stores")
    if question.get("black_owned") and not all(s.black_owned for s in stores):
        problems.append("shows a store that isn't marked Black-owned")
    if question.get("cheapest"):
        prices = [s.price for s in catalog.sightings if s.price and matches(question["words"], pack_text(s.pack))]
        if min(prices) not in [s.price for _, _, s in cards if s]:
            problems.append(f"missed the lowest price (${min(prices):.2f})")
    if "say" in question and not matches(question["say"], reply):
        problems.append("doesn't say what it should")
    if "dont_say" in question and matches(question["dont_say"], reply):
        problems.append("says something it shouldn't")
    return problems


def example_answers(question, catalog):
    """Every sighting that would pass as a single card. Proves the question is fair.

    Recent sightings, or the older ones when nothing recent fits (or the question asks for them)."""
    rules = {k: v for k, v in question.items() if k not in ("say", "dont_say", "all_stores", "cheapest", "priced", "before")}
    rules["cards"] = "any"   # so checking an example doesn't look for more examples

    def passes(s):
        return not find_problems(rules, "Seen a while back.", [{"pack": s.pack.key, "store": s.store.key}], catalog)

    recent = [] if question.get("before") else [s for s in catalog.sightings if passes(s)]
    return recent or [s for s in catalog.before if passes(s)]
