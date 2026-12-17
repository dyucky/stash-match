"""Check the live Ravelry API still works the way app/ravelry.py expects.

Run from the project folder: python -m scripts.check_api
Needs real credentials in .env. Never prints them.
"""

from __future__ import annotations

import sys
from collections import Counter

from app.config import load_settings
from app.matching import FIBERS, has_fiber
from app.ravelry import RavelryClient, RavelryError


def main() -> int:
    client = RavelryClient(load_settings())
    problems = []

    def check(label: str, ok: bool, detail: object = "") -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {label} {detail}")
        if not ok:
            problems.append(label)

    try:
        yarns = client.search_yarns("cascade 220")
        check("yarn search returns yarns", bool(yarns), len(yarns))
        for field in ("brand", "weight", "yards", "grams", "fibers", "photo"):
            filled = sum(bool(getattr(y, field)) for y in yarns)
            check(f"yarn {field}", filled > 0, f"{filled}/{len(yarns)}")

        for weight in ("worsted", "light-fingering", "dk", "super-bulky"):
            for craft in ("knitting", "crochet"):
                found = client.patterns(weight=weight, crafts=[craft], yards=660)
                right = sum(
                    p.weight == weight and p.craft == craft and 0 < (p.yards_min or 0) <= 660
                    for p in found
                )
                check(
                    f"{craft} {weight} filters",
                    bool(found) and right >= 0.9 * len(found),
                    f"{right}/{len(found)} {dict(Counter((p.craft, p.weight) for p in found).most_common(3))}",
                )
        for field in ("designer", "yards_min", "rating", "photo", "url", "yarn_ids", "projects", "favorites"):
            filled = sum(bool(getattr(p, field)) for p in found)
            check(f"pattern {field}", filled > 0, f"{filled}/{len(found)}")

        free = client.patterns(weight="worsted", crafts=["knitting"], yards=660, free_only=True)
        check("free filter", bool(free) and all(p.free for p in free), len(free))

        for fiber in FIBERS:
            found = client.patterns(
                weight="worsted", crafts=["knitting"], yards=660, fibers=[fiber]
            )
            suggested = client.yarns(i for p in found for i in p.yarn_ids)
            right = sum(
                any(i in suggested and has_fiber(suggested[i].fibers, fiber) for i in p.yarn_ids)
                for p in found
            )
            check(f"{fiber} filter", right >= 0.5 * len(found) > 0, f"{right}/{len(found)}")
    except RavelryError as error:
        print(f"FAIL {error}")
        return 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
