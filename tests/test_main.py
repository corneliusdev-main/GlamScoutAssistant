from types import SimpleNamespace as Obj

import pytest
import requests
from fastapi.testclient import TestClient

from app import main
from app.limits import Limits


@pytest.fixture
def web(catalog, monkeypatch):
    monkeypatch.setattr(main, "current_catalog", lambda: catalog)
    monkeypatch.setattr(main, "limits", Limits(per_visitor=2))
    turned_off = Obj(api_key=None, auth_token=None, credentials=None)
    monkeypatch.setattr(main.anthropic, "Anthropic", lambda **_: turned_off)
    return TestClient(main.app)


def test_lookups_work_without_a_key(web):
    assert web.get("/lookups/packs", params={"words": "ruwa"}).json()["total_found"] == 1
    assert web.get("/lookups/packs/p1/stores").json()["total_found"] == 2
    assert web.get("/lookups/stores", params={"near": "Tucker"}).status_code == 200


def test_ask_says_when_it_is_off(web):
    assert web.post("/ask", json={"question": "ruwa near decatur"}).status_code == 503


def test_ask_limits_each_visitor(web, monkeypatch):
    turned_on = Obj(api_key="not-a-real-key", auth_token=None, credentials=None)
    monkeypatch.setattr(main.anthropic, "Anthropic", lambda **_: turned_on)
    monkeypatch.setattr(main.assistant, "ask", lambda *_: {"reply": "Hi", "cards": []})
    codes = [web.post("/ask", json={"question": "ruwa"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_ask_rejects_very_long_questions(web):
    assert web.post("/ask", json={"question": "a" * 301}).status_code == 422


def test_database_trouble_is_a_clear_503(web, monkeypatch):
    def broken():
        raise requests.ConnectionError
    monkeypatch.setattr(main, "current_catalog", broken)
    assert web.get("/lookups/stores").status_code == 503


def test_limits_reset_with_time():
    now = [0]
    limits = Limits(per_visitor=1, everyone=2, clock=lambda: now[0])
    assert limits.allow("a") and not limits.allow("a")
    assert limits.allow("b") and not limits.allow("c")   # everyone's daily cap
    now[0] = 24 * 60 * 60
    assert limits.allow("a")
