# Stash Match

Enter the yarn you have and find knitting and crochet patterns it can make, using Ravelry.

- Pick a yarn by brand, or choose a yarn weight if you don't know the brand.
- Enter skeins, yards, meters or grams.
- Filter by craft, fiber content and free patterns.
- Results are sorted by best match, and every search is saved on the History page.

Planned work is in [TODO.md](TODO.md).

## Set up

1. Create a free app at https://www.ravelry.com/pro/developer with "Basic Auth: read only".
2. Copy `.env.example` to `.env` and fill in the username and password Ravelry gives you.
   Git ignores `.env`; never commit it.

Then run the site with Docker or with Python. Each keeps its own accounts and history.

### With Docker

Start Docker Desktop, then create your login and start the site:

```
docker compose build
docker compose run --rm site python -m scripts.set_login
docker compose up -d
```

Open http://127.0.0.1:8010. Accounts and history live in the `data` volume, so they survive
rebuilds. `docker compose down` stops the site; adding `-v` also deletes that data.

### With Python 3.12

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m scripts.set_login
python -m uvicorn app.main:app --port 8010
```

Open http://127.0.0.1:8010. Accounts and history live in `data/stash.db`.

Run `set_login` again to reset your password. That also signs out every browser.

## How matching works

A pattern must match the yarn weight, the craft, any fiber or free-only filter, and need no more
yarn than you have. What's left is scored out of 100:

| Points | For |
|---|---|
| 50 | How much of your yarn it uses |
| 25 | How close its suggested yarn is to yours |
| 15 | Every size fits, not just the smaller ones |
| 10 | Its Ravelry rating, discounted if there are few ratings |

If the brand is unknown and no fiber is chosen, there's no yarn to compare, so the other three
parts are scaled up to 100. The points are constants in `app/matching.py`.

Up to 200 popular patterns are checked per craft, so "best match" means best of those, not of all
of Ravelry. Grams of an unknown brand are converted with typical lengths for the weight, and the
page says when yardage is an estimate.

## Code

| Path | What it does |
|---|---|
| `app/main.py` | Routes, and the login requirement |
| `app/ravelry.py` | Everything that talks to Ravelry |
| `app/matching.py` | Unit conversion, filters and scoring |
| `app/auth.py`, `app/history.py`, `app/db.py` | Accounts, saved searches, SQLite |
| `static/` | The pages, in plain HTML, CSS and JavaScript |
| `scripts/check_api.py` | Checks the live Ravelry API still behaves as expected |

## Tests

Ravelry is faked in tests, so they need no keys or network.

```
python -m pytest --cov --cov-report=term-missing --cov-report=xml
diff-cover coverage.xml --compare-branch=origin/main --fail-under=90
```

## Pull requests

`.github/workflows/tests.yml` runs on every pull request. It fails if a test fails, if overall
coverage of `app/` is under 85%, or if fewer than 90% of the changed lines are tested. The
JavaScript and `scripts/` aren't measured.

GitHub's free plan can't block merging on a private repo, so a failed check is a warning. To make
it a requirement, make the repo public or upgrade to GitHub Pro. Then, under Settings > Rules >
Rulesets, add a ruleset for `main` that requires a pull request and the `tests` status check.
