"""The web service. Start it with:  uvicorn app.main:app --reload
Then open http://127.0.0.1:8000/docs to try every address in your browser.
"""

import hmac
import logging
import os

import anthropic
import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import assistant, lookups
from app.catalog import current_catalog
from app.limits import Limits

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")

# Only glamscoutapp.com knows this password, so nobody can skip the site and use up
# the AI budget. On your own Mac there's no password, and everything is open.
SITE_PASSWORD = os.environ.get("SITE_PASSWORD", "")
ONLINE = "RENDER" in os.environ or "K_SERVICE" in os.environ   # Render and Google Cloud Run set these

app = FastAPI(title="Ask Glam Scout")
limits = Limits()


@app.middleware("http")
async def only_our_site(request: Request, call_next):
    """Online, every address needs the password. If we forgot to set one, nothing opens."""
    if ONLINE or SITE_PASSWORD:
        sent = request.headers.get("x-site-password", "")
        if not SITE_PASSWORD or not hmac.compare_digest(sent.encode(), SITE_PASSWORD.encode()):
            return JSONResponse({"detail": "Not found"}, status_code=404)
    return await call_next(request)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300, examples=["French curl braiding hair near Decatur under $10"])
    adult: bool = Field(default=False, description="True once the shopper says they're 18 or older.")


@app.exception_handler(requests.RequestException)
def database_down(request: Request, error: requests.RequestException):
    log.error("shelf data didn't load: %s", type(error).__name__)
    return JSONResponse({"detail": "The shelf data isn't loading. Try again soon."}, status_code=503)


@app.get("/health")
def health():
    """The website calls this when someone opens the Ask page: it wakes the server and loads the data."""
    current_catalog()
    return {"ok": True}


# The four lookups on their own. No AI, no cost: handy for checking the data.

@app.get("/lookups/packs")
def packs(words: str, near: str | None = None, max_price: float | None = None):
    return lookups.search_packs(current_catalog(), words, near, max_price)


@app.get("/lookups/packs/{pack}/stores")
def pack_stores(pack: str, near: str | None = None):
    return lookups.stores_with_pack(current_catalog(), pack, near)


@app.get("/lookups/stores")
def stores(near: str | None = None, name: str | None = None, black_owned: bool = False):
    return lookups.find_stores(current_catalog(), near, name, black_owned)


@app.get("/lookups/history")
def history(words: str | None = None, store: str | None = None, near: str | None = None):
    return lookups.pack_history(current_catalog(), words, store, near)


@app.post("/ask")
def ask(body: Question, request: Request):
    """The AI part: Claude picks the lookups and writes a short answer."""
    if not body.adult:
        raise HTTPException(403, "The assistant is for people 18 and older.")
    client = anthropic.Anthropic(timeout=30, max_retries=1)
    if not (client.api_key or client.auth_token or client.credentials):
        raise HTTPException(503, "The assistant isn't switched on yet: no Claude sign-in or key.")
    # Online, every request comes from our site, so the site says which visitor it is.
    visitor = request.headers.get("x-visitor") or request.client.host
    if not limits.allow(visitor):
        raise HTTPException(429, "The assistant needs a break. Try again later, or use the regular search.")

    catalog = current_catalog()
    try:
        return assistant.ask(body.question, catalog, client)
    except anthropic.RateLimitError:
        raise HTTPException(503, "The assistant is busy. Try again in a minute.")
    except (anthropic.APIStatusError, anthropic.APIConnectionError, assistant.AssistantError) as error:
        log.error("no answer: %s %s", type(error).__name__, getattr(error, "status_code", error))
        raise HTTPException(503, "The assistant couldn't answer that. Try the search instead.")
