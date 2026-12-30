"""Asks one Claude model all 40 questions and scores the answers. This costs money.

  .venv/bin/python -m evals.run --check                  free: are the questions fair?
  .venv/bin/python -m evals.run claude-haiku-5-5          about 3 cents
  .venv/bin/python -m evals.run claude-sonnet-5-6 --new   only the 10 newer questions
  .venv/bin/python -m evals.run claude-sonnet-5-6 --history   only the 8 about older sightings
"""

import json
import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import anthropic

from app import assistant
from app.catalog import fetch_catalog
from evals.questions import HISTORY_QUESTIONS, NEW_QUESTIONS, QUESTIONS
from evals.score import example_answers, find_problems

RESULTS = pathlib.Path(__file__).parent / "results"
AT_ONCE = 8

# Dollars per million tokens: input, saving to cache, reading from cache, output.
PRICES = {
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}


class Recorder:
    """Sits between our code and Claude, and keeps each response so we can score it."""

    def __init__(self, client):
        self.client, self.responses = client, []
        self.beta = self.messages = self

    def create(self, **request):
        response = self.client.beta.messages.create(**request)
        self.responses.append(response)
        return response

    def cost(self, model):
        new, save, read, out = PRICES[model]
        return sum(r.usage.input_tokens * new + (r.usage.cache_creation_input_tokens or 0) * save
                   + (r.usage.cache_read_input_tokens or 0) * read + r.usage.output_tokens * out
                   for r in self.responses) / 1_000_000


def try_question(question, model, catalog, client):
    recorder, started = Recorder(client), time.monotonic()
    reply, picks = "", []
    try:
        assistant.ask(question["ask"], catalog, recorder, model=model)
        # Score what Claude really wrote, before our safety net tidied it up.
        written = [b.text for b in recorder.responses[-1].content if b.type == "text"][-1]
        answer = json.loads(written)
        reply, picks = answer["reply"], answer["picks"]
        problems = find_problems(question, reply, picks, catalog)
    except (assistant.AssistantError, anthropic.APIError) as error:
        problems = [f"no answer: {type(error).__name__}: {error}"]
    lookups = [[b.name, b.input] for r in recorder.responses for b in r.content if b.type == "tool_use"]
    return {"ask": question["ask"], "pass": not problems, "problems": problems, "reply": reply, "picks": picks,
            "lookups": lookups, "seconds": round(time.monotonic() - started, 1), "cost": recorder.cost(model)}


def check_questions(catalog):
    for number, question in enumerate(QUESTIONS + NEW_QUESTIONS + HISTORY_QUESTIONS, 1):
        if question["cards"] == "some":
            examples = example_answers(question, catalog)
            mark = "ok " if examples else "BAD"
            print(f"{mark} {number:2} {question['ask'][:60]:60} {len(examples)} good answers")


def main():
    catalog = fetch_catalog()
    if sys.argv[1:] == ["--check"]:
        return check_questions(catalog)
    model = sys.argv[1]
    questions, name = QUESTIONS, model
    if "--new" in sys.argv:
        questions, name = NEW_QUESTIONS, f"{model}-new"
    if "--history" in sys.argv:
        questions, name = HISTORY_QUESTIONS, f"{model}-history"
    client = anthropic.Anthropic(timeout=60, max_retries=3)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda q: try_question(q, model, catalog, client), questions))

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
    seconds = sorted(r["seconds"] for r in results)
    print(f"{name}: {sum(r['pass'] for r in results)}/{len(results)} passed, "
          f"${sum(r['cost'] for r in results):.3f} total, typical {seconds[len(seconds) // 2]}s, slowest {seconds[-1]}s")
    for number, result in enumerate(results, 1):
        if not result["pass"]:
            print(f"  {number:2} {result['ask'][:50]:50} {'; '.join(result['problems'])[:230]}")


if __name__ == "__main__":
    main()
