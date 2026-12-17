# Stash Match

Enter the yarn you have and find knitting and crochet patterns it can make, using Ravelry.

- Pick a yarn by brand, or choose a yarn weight if you don't know the brand.
- Enter skeins, yards, meters or grams.
- Filter by craft, fiber content and free patterns.
- Results are sorted by best match, and every search is saved on the History page.
- Each pattern shows its Ravelry usage: projects made, favorites and queues. Saved searches keep
  the counts from that day. Ravelry doesn't report API usage or limits, so those aren't tracked.

Planned work is in [TODO.md](TODO.md).

## Hosting

The site runs in a Docker container, defined in `Dockerfile` and `docker-compose.yml`. Accounts and
search history live in the `data` volume, and the Ravelry keys are read from `.env` when the
container starts. It will eventually be at dyucky.com/stash-match.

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
