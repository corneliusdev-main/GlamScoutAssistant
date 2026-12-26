from app.lookups import find_stores, search_packs, stores_with_pack
from app.search import parse


def titles(result):
    return [pack["title"] for pack in result["packs"]]


def test_words_become_terms():
    assert parse('26 inch jet black ruwa packs') == [
        ("inches", 26), ("color", "jet black"), ("word", "ruwa"), ("word", "pack")]


def test_search_handles_order_length_color_and_typos(catalog):
    assert titles(search_packs(catalog, "1b ruwa 24 inch")) == ["Sensationnel Ruwa Pre-Stretched Braid"]
    assert titles(search_packs(catalog, "frensh curl")) == ["Freetress French Curl"]
    assert titles(search_packs(catalog, "blonde curl")) == ["Freetress French Curl"]


def test_glue_is_not_glueless(catalog):
    assert search_packs(catalog, "glueless")["total_found"] == 1
    assert search_packs(catalog, "glue")["packs"] == []


def test_crochet_packs_named_braid_count_as_braiding_hair(catalog):
    assert titles(search_packs(catalog, "water wave braiding hair")) == ["Freetress Braid Water Wave"]
    assert "African Pride Braid Sheen Spray" not in titles(search_packs(catalog, "braiding hair"))


def test_packs_nobody_has_seen_stay_out(catalog):
    assert search_packs(catalog, "never")["packs"] == []


def test_close_matches_are_labeled(catalog):
    result = search_packs(catalog, "ruwa 30 inch")
    assert result["matches_every_word"] is False
    assert titles(result) == ["Sensationnel Ruwa Pre-Stretched Braid"]


def test_near_uses_only_nearby_prices_and_dates(catalog):
    pack = search_packs(catalog, "ruwa", near="Decatur")["packs"][0]
    assert (pack["stores"], pack["lowest_price"], pack["seen_at"][0]["last_seen"]) == (1, 7.99, "Dec 5")
    assert search_packs(catalog, "ruwa", near="Decatur", max_price=6)["packs"] == []


def test_each_pack_lists_its_best_stores_first(catalog):
    def first_store(words, near=None):
        return search_packs(catalog, words, near)["packs"][0]["seen_at"][0]["name"]

    assert first_store("ruwa") == "Marietta Beauty"               # the cheapest
    assert first_store("ruwa", near="Marietta") == "Marietta Beauty"
    assert first_store("honey blonde ruwa") == "Decatur Beauty"   # the only one with color 27


def test_missing_prices_are_reported_not_hidden(catalog):
    result = search_packs(catalog, "edge booster", max_price=5)
    assert result["packs"] == []
    assert result["left_out_because_no_price_was_recorded"] == 1


def test_unknown_place_lists_real_cities(catalog):
    result = search_packs(catalog, "ruwa", near="Buckhead")
    assert result["cities"] == ["Decatur", "Marietta", "Tucker"]


def test_stores_with_pack_order(catalog):
    assert [s["name"] for s in stores_with_pack(catalog, "p1")["stores"]] == ["Decatur Beauty", "Marietta Beauty"]
    near = stores_with_pack(catalog, "p1", near="30060")["stores"]
    assert near[0]["name"] == "Marietta Beauty" and near[0]["miles_from_place"] == 0
    assert "error" in stores_with_pack(catalog, "p999")


def test_find_stores(catalog):
    assert [s["name"] for s in find_stores(catalog, near="decatur")["stores"]] == ["Decatur Beauty", "Tucker Beauty"]
    assert find_stores(catalog, name="tucker")["stores"][0]["kind"] == "salon"
    assert find_stores(catalog, black_owned=True)["total_found"] == 1
    assert find_stores(catalog, name="marietta")["stores"][0]["city"] == "Marietta"
