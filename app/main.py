"""The web service. Start it with:  uvicorn app.main:app --reload
Then open http://127.0.0.1:8000/docs to try every address in your browser.
"""

import logging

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

app = FastAPI(title="Ask Glam Scout")
limits = Limits()


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300, examples=["French curl braiding hair near Decatur under $10"])


@app.exception_handler(requests.RequestException)
def database_down(request: Request, error: requests.RequestException):
    log.error("shelf data didn't load: %s", type(error).__name__)
    return JSONResponse({"detail": "The shelf data isn't loading. Try again soon."}, status_code=503)


@app.get("/health")
def health():
    return {"ok": True}


# The three lookups on their own. No AI, no cost: handy for checking the data.

@app.get("/lookups/packs")
def packs(words: str, near: str | None = None, max_price: float | None = None):
    return lookups.search_packs(current_catalog(), words, near, max_price)


@app.get("/lookups/packs/{pack}/stores")
def pack_stores(pack: str, near: str | None = None):
    return lookups.stores_with_pack(current_catalog(), pack, near)


@app.get("/lookups/stores")
def stores(near: str | None = None, name: str | None = None, black_owned: bool = False):
    return lookups.find_stores(current_catalog(), near, name, black_owned)


@app.post("/ask")
def ask(body: Question, request: Request):
    """The AI part: Claude picks the lookups and writes a short answer."""
    client = anthropic.Anthropic(timeout=30, max_retries=1)
    if not (client.api_key or client.auth_token or client.credentials):
        raise HTTPException(503, "The assistant isn't switched on yet: no Claude sign-in or key.")
    if not limits.allow(request.client.host):
        raise HTTPException(429, "That's a lot of questions! Try again in an hour.")

    catalog = current_catalog()
    try:
        return assistant.ask(body.question, catalog, client)
    except anthropic.RateLimitError:
        raise HTTPException(503, "The assistant is busy. Try again in a minute.")
    except (anthropic.APIStatusError, anthropic.APIConnectionError, assistant.AssistantError) as error:
        log.error("no answer: %s %s", type(error).__name__, getattr(error, "status_code", error))
        raise HTTPException(503, "The assistant couldn't answer that. Try the search instead.")
