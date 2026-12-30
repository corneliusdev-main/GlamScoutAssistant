"""Tests the conversation with a pretend Claude, so they cost nothing."""

import json
from types import SimpleNamespace as Obj

import pytest

from app.assistant import PLAIN_REPLY, AssistantError, ask


class PretendClaude:
    """Plays back a list of ready-made responses and remembers what it was sent."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []
        self.beta = Obj(messages=Obj(create=self.create))

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.responses.pop(0)


def response(stop_reason, *content):
    usage = Obj(input_tokens=1, output_tokens=1, cache_read_input_tokens=0)
    return Obj(stop_reason=stop_reason, content=list(content), usage=usage)


def wants(name, id="t1", **values):
    return Obj(type="tool_use", id=id, name=name, input=values)


def says(reply, *picks):
    picks = [{"pack": pack, "store": store} for pack, store in picks]
    return response("end_turn", Obj(type="text", text=json.dumps({"reply": reply, "picks": picks})))


def test_runs_every_lookup_then_answers_from_our_data(catalog):
    claude = PretendClaude(
        response("tool_use", wants("search_packs", "t1", words="ruwa"), wants("find_stores", "t2", near="Decatur")),
        says("Ruwa was spotted in Decatur.", ("p1", "s1")))
    answer = ask("ruwa near decatur", catalog, claude)

    results = claude.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert json.loads(results[0]["content"])["packs"][0]["pack"] == "p1"
    assert answer["reply"] == "Ruwa was spotted in Decatur."
    card = answer["cards"][0]
    assert (card["store"]["name"], card["price"], card["last_seen"]) == ("Decatur Beauty", 7.99, "Dec 5")
    assert card["photo"] == "/photo/thumb/a/b.jpg"


def test_bad_tool_calls_go_back_as_errors(catalog):
    claude = PretendClaude(
        response("tool_use", wants("search_packs", "t1", wrong="x"), wants("delete_everything", "t2")),
        says("Sorry, nothing fits."))
    ask("ruwa", catalog, claude)
    assert all(r["is_error"] for r in claude.requests[1]["messages"][-1]["content"])


def test_made_up_picks_are_dropped(catalog):
    # An unknown pack, a pack at a store it was never seen in, and an empty pick.
    claude = PretendClaude(says("Here you go.", ("p99", "s1"), ("p2", "s1"), (None, None)))
    assert ask("french curl", catalog, claude)["cards"] == []


def test_an_older_sighting_is_marked_on_its_card(catalog):
    claude = PretendClaude(says("It was there a while back, so call first.", ("p7", "s1"), ("p1", "s1")))
    older, recent = ask("yanky twist", catalog, claude)["cards"]
    assert (older["before"], older["last_seen"]) == (True, "Aug 29, 2026")
    assert (recent["before"], recent["last_seen"]) == (False, "Dec 5")


@pytest.mark.parametrize("reply", ["It's in stock at Decatur Beauty!", "Only $3.50 at Decatur Beauty."])
def test_claims_we_cannot_back_up_are_replaced(catalog, reply):
    assert ask("ruwa", catalog, PretendClaude(says(reply, ("p1", "s1"))))["reply"] == PLAIN_REPLY


def test_a_price_from_the_question_is_fine(catalog):
    reply = "Nothing under $5 yet."
    assert ask("ruwa under $5", catalog, PretendClaude(says(reply)))["reply"] == reply


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_a_cut_off_response_never_runs_tools(catalog, stop):
    claude = PretendClaude(response(stop, wants("search_packs", words="ruwa")))
    with pytest.raises(AssistantError):
        ask("ruwa", catalog, claude)
    assert len(claude.requests) == 1


def test_gives_up_after_the_step_limit(catalog):
    claude = PretendClaude(*[response("tool_use", wants("search_packs", words="ruwa")) for _ in range(9)])
    with pytest.raises(AssistantError):
        ask("ruwa", catalog, claude)
    assert len(claude.requests) == 6


def test_haiku_goes_without_the_backup_model(catalog):
    for model, has_backup in [("claude-haiku-5-5", False), ("claude-opus-5-6", True)]:
        claude = PretendClaude(says("Hi."))
        ask("ruwa", catalog, claude, model=model)
        assert ("fallbacks" in claude.requests[0]) is has_backup
