from evals.score import find_problems


def pick(pack=None, store=None):
    return {"pack": pack, "store": store}


def test_a_good_answer_passes(catalog):
    rules = {"cards": "some", "words": "ruwa", "max_price": 8, "color": r"^1B$", "near": ("Decatur", 10)}
    assert find_problems(rules, "Seen at Decatur Beauty.", [pick("p1", "s1")], catalog) == []


def test_each_rule_catches_its_mistake(catalog):
    def problems(rules, picks, reply="Hi."):
        return " ".join(find_problems({"cards": "some", **rules}, reply, picks, catalog))

    assert "shows no cards" in problems({}, [])
    assert "no record" in problems({}, [pick("p2", "s1")])
    assert "wrong product" in problems({"words": "ruwa"}, [pick("p2", "s2")])
    assert "over budget" in problems({"max_price": 7}, [pick("p1", "s1")])
    assert "color" in problems({"color": r"613"}, [pick("p1", "s1")])
    assert "too far" in problems({"near": ("Decatur", 10)}, [pick("p1", "s2")])
    assert "Black-owned" in problems({"black_owned": True}, [pick(None, "s2")])
    assert "lowest price" in problems({"words": "ruwa", "cheapest": True}, [pick("p1", "s1")])
    assert "where they were seen" in problems({"words": "ruwa"}, [pick("p1")])
    assert "live stock" in problems({}, [pick("p1", "s1")], "Yes, it's in stock!")
    assert "live stock" not in problems({}, [pick("p1", "s1")], "I can’t promise it's in stock.")


def test_older_sightings_need_care(catalog):
    def problems(rules, picks, reply):
        return " ".join(find_problems({"cards": "some", **rules}, reply, picks, catalog))

    older_ruwa, yanky = pick("p1", "s3"), pick("p7", "s1")
    assert "recent ones fit" in problems({"words": "ruwa"}, [older_ruwa], "It was there a while back.")
    assert problems({"words": "yanky"}, [yanky], "It was there a while back.") == ""   # nothing recent fits
    assert "without saying it's old" in problems({"words": "yanky"}, [yanky], "Decatur Beauty has it!")
    assert "doesn't show the older" in problems({"before": True}, [pick("p1", "s1")], "Here you go.")
    assert "over budget" in problems({"max_price": 20}, [yanky], "It was there a while back.")
