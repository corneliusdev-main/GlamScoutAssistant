"""Finds packs from a shopper's words.

These are the same rules as the website's search (GlamScout/site/search.js):
every word counts, in any order; plurals, small typos, "28 inch" and color
names all work. This is ordinary code, not AI.
"""

import re
from functools import lru_cache

from app.catalog import CATEGORY_NAMES

FILLER = {"a", "an", "and", "the", "for", "with", "of", "in", "on", "to", "near", "me", "my",
          "hair", "style", "some", "any", "please", "inch"}

# What shoppers call a color -> the codes printed on packs.
COLORS = [
    ("natural black", ["1b"]), ("medium brown", ["4"]), ("honey blonde", ["27"]),
    ("light auburn", ["30"]), ("dark auburn", ["33"]), ("dark brown", ["2"]),
    ("copper red", ["350"]), ("jet black", ["1"]), ("off black", ["1b"]),
    ("burgundy", ["99j", "bug", "burg"]), ("blonde", ["613"]),
]
ALTERNATIVES = {
    "blond": ["blonde", "blond", "613"], "weave": ["weave", "bundle"],
    "weaving": ["weaving", "bundle"], "braid": ["braid", "braiding"],
    "braided": ["braided", "braiding"], "eyelash": ["lash"], "pony": ["ponytail"],
    "women": ["woman", "female"], "woman": ["woman", "female"],
}


def _fold(text):
    text = re.sub(r"[‘’‛ʼ']", "", text.lower())
    return re.sub(r"[“”″]", '"', text)


def _singular(word):
    if len(word) <= 3 or not word.endswith("s") or word.endswith(("ss", "us")):
        return word
    return word[:-2] if word.endswith(("shes", "ches", "xes", "zes")) else word[:-1]


def split_words(text):
    return re.findall(r"[^\W_]+", _fold(text))


def _is_near(left, right, limit):
    """True when `right` is at most `limit` typos away from `left`."""
    if abs(len(left) - len(right)) > limit or len(right) < 4:
        return False
    previous = list(range(len(right) + 1))
    for row, left_letter in enumerate(left):
        current = [row + 1]
        for column, right_letter in enumerate(right):
            current.append(min(previous[column + 1] + 1, current[column] + 1,
                               previous[column] + (left_letter != right_letter)))
        if min(current) > limit:
            return False
        previous = current
    return previous[-1] <= limit


def parse(text, filler=FILLER):
    """Breaks "26 inch jet black ruwa" into terms: a length, a color and a word."""
    rest, terms = _fold(text), []

    def take_length(match):
        terms.append(("inches", int(match.group(1))))
        return " "

    def take_size(match):
        terms.append(("word", f"{match.group(1)}x{match.group(2)}"))
        return " "

    rest = re.sub(r'(\d{1,2})[\s-]*(?:"|inches|inch|in\b)', take_length, rest)
    rest = re.sub(r"(\d{1,2})\s*[x×*]\s*(\d{1,2})\b", take_size, rest)
    for name, _ in COLORS:
        pattern = r"\b" + name.replace(" ", r"\s+") + r"\b"
        if re.search(pattern, rest):
            terms.append(("color", name))
            rest = re.sub(pattern, " ", rest, count=1)
    for raw in split_words(rest):
        if raw.isdecimal():
            terms.append(("number", int(raw)))
        elif raw not in filler and _singular(raw) not in filler:
            terms.append(("word", _singular(raw)))

    terms = list(dict.fromkeys(terms))  # drops repeats, keeps the order
    return terms if terms or not filler else parse(text, set())


class SearchWords:
    """A pack folded into words once, ready to compare with a search."""

    def __init__(self, pack, include_before):
        kind = CATEGORY_NAMES.get(pack.category, "More")
        if pack.category.startswith("wig_") and pack.category != "wig_care":
            kind += " wig"
        # The website leaves the length out when the name already says it.
        length = "" if pack.length and pack.length in pack.name else pack.length
        colors = pack.colors | pack.old_colors if include_before else pack.colors
        other = " ".join([pack.brand, pack.line, kind, length, pack.extra_words, *sorted(colors)])
        self.name = [_singular(word) for word in split_words(pack.name)]
        self.other = [_singular(word) for word in split_words(other)]
        # Crochet and loc packs sold as "Braid" (Freetress Braid Water Wave) are braiding
        # hair to a shopper. Braid sprays and gels aren't, so only those two kinds count.
        if pack.category in ("crochet", "locs") and "braid" in split_words(pack.title):
            self.other.append("braiding")
        self.inches = [int(number) for number in re.findall(r"\d+", length)]


def color_codes(text):
    """The codes a shopper may mean: "honey blonde 1b" -> {"27", "honey", "blonde", "1b"}."""
    codes = set(split_words(text))
    for kind, value in parse(text):
        if kind == "color":
            codes.update(dict(COLORS)[value])
    return codes


def _begins(longer, word):
    """"bund" finds "bundle", but "glue" is not "glueless"."""
    return longer.startswith(word) and longer != word + "less"


def _word_points(word, pack):
    if word in pack.name:
        return 4
    if len(word) >= 3 and any(_begins(other, word) for other in pack.name):
        return 3
    if word in pack.other:
        return 2
    if len(word) >= 3 and any(_begins(other, word) for other in pack.other):
        return 1
    typos = 2 if len(word) >= 8 else 1 if len(word) >= 5 else 0
    if not typos:
        return 0
    if any(_is_near(word, other, typos) for other in pack.name):
        return 2
    return 1 if any(_is_near(word, other, typos) for other in pack.other) else 0


def _points(term, pack):
    """How well a pack answers one term. 0 means it doesn't."""
    kind, value = term
    if kind == "inches":
        return 3 if value in pack.inches else 0
    if kind == "number":
        if value in pack.inches or str(value) in pack.name:
            return 3
        return 2 if str(value) in pack.other else 0
    if kind == "color":
        if any(code in pack.other or code in pack.name for code in dict(COLORS)[value]):
            return 3
        each = [_word_points(word, pack) for word in value.split()]
        return 0 if 0 in each else sum(each)
    for word in ALTERNATIVES.get(value, [value]):
        if found := _word_points(word, pack):
            return found
    return 0


@lru_cache(maxsize=4)
def _prepared(catalog, include_before):
    return [(pack, SearchWords(pack, include_before)) for pack in catalog.packs.values()
            if include_before or catalog.sightings_of[pack.key]]


def search(catalog, text, include_before=False):
    """Returns (packs, exact), best first. When nothing answers every word,
    it returns the packs that miss just one, with exact=False.

    Only packs seen in the last 90 days count, unless include_before is True."""
    terms = parse(text)
    if not terms:
        return [], True
    scored = []
    for pack, words in _prepared(catalog, include_before):
        each = [_points(term, words) for term in terms]
        hits = sum(1 for points in each if points)
        scored.append((hits, sum(each), len(catalog.sightings_of[pack.key]), pack))
    scored.sort(key=lambda row: (-row[1], -row[2], row[3].title))

    packs = [row[3] for row in scored if row[0] == len(terms)]
    if packs or len(terms) == 1:
        return packs, True
    return [row[3] for row in scored if row[0] == len(terms) - 1], False
