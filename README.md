# Ask Glam Scout

A shopper asks a question in plain words, like *"French curl braiding hair near
Decatur under $10"*, and gets back packs and stores that real people have spotted
on shelves around Atlanta.

**Try it live: [glamscoutapp.com/ask](https://glamscoutapp.com/ask)** (18 and older; the
first answer can take about a minute if the free server is asleep)

Built with Python, FastAPI and the Claude API (tool use and structured outputs),
on top of [Glam Scout](https://glamscoutapp.com)'s public shelf data.

<img src="docs/screenshot.jpg" width="320" alt="The Ask page on a phone. The question is French curl braiding hair near Decatur under $10, and the answer shows packs with photos, stores, prices and the dates they were seen.">

## How it works

```
question ──> FastAPI ──> Claude ──"run search_packs"──> our Python lookup
                           ^                                   │
                           └────────── the results ────────────┘
                           │
                           └──> short reply + picks ──> cards built from our data
```

- **Claude chooses, our code answers.** Claude picks which pack and store to show.
  Titles, prices and dates come from the database, so it can't make them up on a card.
- **Made-up picks are dropped.** A pack nobody has seen at that store never becomes a card.
- **No stock promises.** A reply that claims "in stock", or a price we don't have, is replaced.
- **Old sightings stay separate.** A regular search covers the last 90 days. `pack_history` looks
  further back, for "did they ever have it?", and those cards say "Seen before. Call first."
- **Adults only, through our site only.** A question needs the 18+ answer, and online every
  request needs a password that only glamscoutapp.com has.
- **Read-only.** The four lookups can't change anything.
- **Limits.** 10 questions an hour per visitor, 50 a day in total, 6 steps per question.

## Read the code in this order

| File | What it teaches |
|---|---|
| `app/catalog.py` | Classes, dictionaries, calling a web API |
| `app/lookups.py` | Functions, lists, sorting and filtering |
| `app/search.py` | Text matching. The hardest file, so save it for last |
| `app/assistant.py` | **The AI part:** the loop where Claude asks for tools |
| `app/main.py` | FastAPI: turning functions into web addresses |
| `app/limits.py` | A small class that counts questions |
| `evals/score.py` | How to grade AI answers with plain rules |

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs and try the lookups. They're free and need no key.

The `/ask` address calls Claude, which costs money. It needs a sign-in first:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Never put a key in the code or in git. To try another model, set `ASSISTANT_MODEL`
(the default is `claude-sonnet-5-6`).

## Put it online

`render.yaml` runs it on Render's free plan. The key and the password live in Render's
dashboard, never in this project. The free server sleeps after 15 quiet minutes and takes
about a minute to wake, so the website calls `/health` when someone opens the Ask page.

## How good is it?

40 questions I wrote the way shoppers type (typos, slang, Spanish, budgets and trick
questions) are scored by plain rules against the live shelf data.

| Model | First version | After fixing the search lookup | Cost per question |
|---|---|---|---|
| Claude Opus 5.6 | 39 of 40 | not rerun | 2.9 cents |
| Claude Sonnet 5.6 | 35 of 40 | **38 of 40** | 1.1 cents |
| Claude Haiku 5.5 | 32 of 40 | 33 to 36 of 40 (4 runs) | under 0.1 cent |

Measured December 26, 2026. The fix: `search_packs` now returns where each pack was
seen, so Claude stopped showing products without a store. The same 40 questions were
used to find the problems and to check the fix, so expect slightly lower scores on
new questions.

To check that, I wrote 10 new questions after the assistant was finished and ran them
once: Sonnet passed **10 of 10**. On the same day it scored 38 of 40 on the original
set again, after small changes to the search and the instructions.

On December 30, 2026 I added `pack_history` with 8 questions of its own, and ran everything
again with Sonnet: **8 of 8** on those, **10 of 10** on the newer ones and **38 of 40** on the
original set, for about 1.3 cents a question. The full run showed 37; one more passed after a
fix to how older colors are matched. Three scoring rules were also corrected that day, because
they marked good answers wrong. The two left both show older or shorter packs next to the
right ones, and say so.

```bash
.venv/bin/python -m evals.run --check            # free: can every question be answered?
.venv/bin/python -m evals.run claude-haiku-5-5   # costs about 2 cents
.venv/bin/python -m evals.run claude-sonnet-5-6 --new   # the 10 newer questions, about 13 cents
.venv/bin/python -m evals.run claude-sonnet-5-6 --history   # the 8 about older sightings, about 10 cents
```

## Test it

```bash
.venv/bin/python -m pytest
```

The tests use a tiny made-up catalog and a pretend Claude, so they're free and work offline.
