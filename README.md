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

## Accounts

The first account is the owner's. Only the owner can add more, on the Accounts page, with a
username, email address and password of any length. Usernames and email addresses must be unique, ignoring case.
Each new account is emailed to the owner, if outgoing mail is set up in `.env` (see
`.env.example`); the account is made either way, and the page says whether the email went.

## How matching works

A pattern must match the yarn weight, the craft, any fiber or free-only filter, and need no more
yarn than you have.

Apparel and accessories (Ravelry's clothing and accessories categories) are left out unless you tick
who they're for: baby (preemie, newborn and baby sizes), child (toddler, child and teen) or adult.
Ravelry tags most patterns with ages; one with no age tag counts as adult. A pattern that's also in
another category, such as home decor, isn't counted as apparel.

When you pick a specific yarn, its own fiber content is used and the fiber options are hidden.
Without one, you can choose up to two fibers. The pattern's suggested yarn must have every fiber chosen, and at
least the percentage set on its slider, if any. Patterns whose yarn content Ravelry doesn't give are
left out and counted. You can also type a fiber that isn't listed. If Ravelry finds patterns with
it, it's added to the list for everyone on the site; if not, you're asked to check the spelling.

Discontinued patterns, which no book, website or shop still has, are always left out.

With a specific yarn, Ravelry is also searched for patterns that suggest that yarn, and those are
listed first, best match first, then everything else. Every filter applies to both.

What's left is scored out of 100:

| Points | For |
|---|---|
| 45 | How much of your yarn it uses, best at 85% |
| 20 | How close its suggested yarn is to yours |
| 15 | Apparel only: every size fits, not just the smaller ones |
| 20 | Popularity on Ravelry, at most: projects 11, favorites 5, queues 3, comments 1 |

Ratings don't count. Projects count for half as much for every five years they've had to build up.
Ravelry gives only totals, so that age is estimated from when the pattern was added. Favorites,
queues and comments don't fade.

Using 85% leaves some yarn spare. Less earns fewer points in proportion, and using all of it earns
half. Apparel is anything Ravelry lists under clothing, hats, mittens and gloves, socks and legwear,
or scarves, shawls and cowls. Other patterns aren't checked for sizes and are judged by whichever
version suits your yarn best.

A pattern that can only be bought in print, not downloaded, loses 10 points.

When a part doesn't apply, such as sizes for a blanket or yarn similarity when the brand is unknown
and no fiber is chosen, the other parts are scaled up to 100. The points are constants in
`app/matching.py`.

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
| `app/mail.py` | Email alerts to the owner |
| `static/` | The pages, in plain HTML, CSS and JavaScript |
| `scripts/check_api.py` | Checks the live Ravelry API still behaves as expected |

## Tests

Ravelry is faked in tests, so they need no keys or network.

```
python -m pytest --cov --cov-report=term-missing --cov-report=xml
diff-cover coverage.xml --compare-branch=origin/main --fail-under=90
```
