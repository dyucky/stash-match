"""Yarn arithmetic, fit rules and scoring. Pure functions: no network, no framework."""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

Unit = Literal["skeins", "yards", "meters", "grams"]

YARDS_PER_METER = 1.0936


@dataclass(frozen=True)
class Weight:
    name: str
    yards_per_100g: int  # typical figure, only used to estimate unknown yarn
    hint: str


# Keyed by the value used in this app's URLs.
WEIGHTS: dict[str, Weight] = {
    "thread": Weight("Thread", 600, "crochet thread"),
    "cobweb": Weight("Cobweb", 1200, "finer than lace"),
    "lace": Weight("Lace", 850, "very fine, 1.5–2.5 mm needles"),
    "light-fingering": Weight("Light Fingering", 500, "thin sock yarn, 2–3 mm needles"),
    "fingering": Weight("Fingering", 420, "sock yarn, 2.25–3.25 mm needles"),
    "sport": Weight("Sport", 320, "3.25–3.75 mm needles"),
    "dk": Weight("DK", 250, "light worsted, 3.75–4.5 mm needles"),
    "worsted": Weight("Worsted", 210, "medium, 4.5–5.5 mm needles"),
    "aran": Weight("Aran", 180, "heavy worsted, 5–5.5 mm needles"),
    "bulky": Weight("Bulky", 130, "chunky, 5.5–8 mm needles"),
    "super-bulky": Weight("Super Bulky", 80, "8–12.75 mm needles"),
    "jumbo": Weight("Jumbo", 45, "roving, 12.75 mm needles and up"),
}

# Each choice lists the fiber names it accepts. Merino is wool, so "wool" finds both.
FIBERS: dict[str, frozenset[str]] = {
    "wool": frozenset({"wool", "merino"}),
    "merino": frozenset({"merino"}),
    "alpaca": frozenset({"alpaca"}),
    "cashmere": frozenset({"cashmere"}),
    "mohair": frozenset({"mohair"}),
    "silk": frozenset({"silk"}),
    "cotton": frozenset({"cotton"}),
    "linen": frozenset({"linen"}),
    "bamboo": frozenset({"bamboo"}),
    "acrylic": frozenset({"acrylic"}),
    "nylon": frozenset({"nylon"}),
}

# Score weights, out of 100.
POINTS_YARN_USED = 45
POINTS_SIMILARITY = 20
POINTS_ALL_SIZES = 15
# Taken off a pattern that can be bought only in print, not downloaded.
POINTS_OFF_PRINT_ONLY = 10
POINTS_POPULARITY = 20  # the most that everything other members do can add

# The ideal pattern uses this share of your yarn, leaving some spare. Less earns fewer
# points in proportion; more loses points until using all of it earns this share.
IDEAL_USE = 0.85
POINTS_AT_FULL_USE = 0.5

# Other fibers can be typed in, like "yak": letters, spaces and hyphens.
FIBER_NAME = re.compile(r"[a-z][a-z -]{1,29}")

# Fibers wanted: a fiber name and the least percentage of the yarn it must make up (0 for
# any amount). A yarn must have every fiber wanted.
FiberWant = tuple[str, float]
MAX_FIBERS = 2

# Ravelry's top categories for things people wear. These patterns are left out unless one
# of the age groups they're for is chosen.
WORN = ("clothing", "accessories")

# Age groups, and the Ravelry attributes for each. A worn pattern tagged with no age is
# taken to be for adults, as most are.
AGE_GROUPS: dict[str, frozenset[str]] = {
    "baby": frozenset({"preemie", "newborn-size", "baby"}),
    "child": frozenset({"toddler", "child", "teen"}),
    "adult": frozenset({"adult"}),
}
AGE_TAGS = frozenset().union(*AGE_GROUPS.values())

# Ravelry categories that come in sizes worth checking. A pattern in any of these, or
# anything below them, has its sizes checked.
SIZED = (
    "clothing",
    "accessories/hat",
    "accessories/hands",
    "accessories/feet-legs",
    "accessories/neck-torso",
)

# How the popularity points are shared out, and the count that earns a full share.
# Points grow with the logarithm of the count: going from 10 to 100 projects matters
# as much as going from 100 to 1,000.
PROJECTS_SHARE, PROJECTS_FULL = 11, 5_000
FAVORITES_SHARE, FAVORITES_FULL = 5, 20_000
QUEUES_SHARE, QUEUES_FULL = 3, 5_000
COMMENTS_SHARE, COMMENTS_FULL = 1, 100

# Projects count for half as much for every this many years they've had to build up.
# Ravelry gives only totals, so their age is estimated from when the pattern was added,
# as if they were spread evenly since then. Favorites, queues and comments don't fade.
HALF_LIFE_YEARS = 5

class InputError(ValueError):
    """The request can't be answered as asked. The message is shown to the user."""


@dataclass(frozen=True)
class Yarn:
    id: int
    name: str
    brand: str = ""
    weight: str | None = None  # a WEIGHTS key
    yards: float | None = None  # per skein
    grams: float | None = None  # per skein
    fibers: frozenset[str] = frozenset()
    # Each fiber with its percentage of the yarn, or None where Ravelry doesn't say.
    fiber_percents: tuple[tuple[str, float | None], ...] = ()
    photo: str | None = None
    permalink: str = ""  # Ravelry's name for it in links and searches


@dataclass(frozen=True)
class Pattern:
    id: int
    name: str
    designer: str = ""
    craft: str = ""
    weight: str | None = None
    yards_min: float | None = None
    yards_max: float | None = None
    rating: float = 0.0
    rating_count: int = 0
    # What Ravelry members have done with it.
    projects: int = 0
    favorites: int = 0
    queued: int = 0
    comments: int = 0
    added: date | None = None  # when it was added to Ravelry
    categories: tuple[str, ...] = ()  # like 'clothing/sweater/pullover'
    ages: frozenset[str] = frozenset()  # AGE_TAGS it's tagged with
    free: bool = False
    photo: str | None = None
    permalink: str = ""
    url: str = ""
    yarn_ids: tuple[int, ...] = ()  # yarns the pattern suggests
    available: bool = True  # False once discontinued: no source still has it
    downloadable: bool = True

    @property
    def print_only(self) -> bool:
        return self.available and not self.downloadable

    @property
    def worn(self) -> bool:
        """Clothing or an accessory. A pattern also in another category isn't counted."""
        return bool(self.categories) and all(
            c.split("/")[0] in WORN for c in self.categories
        )

    @property
    def age_groups(self) -> set[str]:
        groups = {g for g, tags in AGE_GROUPS.items() if self.ages & tags}
        return groups or {"adult"}

    @property
    def sized(self) -> bool:
        return is_sized(self.categories)


@dataclass(frozen=True)
class Match:
    pattern: Pattern
    score: int
    all_sizes: bool | None  # None when sizes aren't checked
    reason: str


@dataclass
class Skipped:
    """Why candidates were left out because Ravelry's data was incomplete."""

    unknown_yardage: int = 0
    unknown_fiber: int = 0


def fiber_key(text: str) -> str:
    """A fiber as typed -> the name it's known by, like ' Baby  Alpaca' -> 'baby alpaca'."""
    key = " ".join(text.lower().split())
    if not FIBER_NAME.fullmatch(key):
        raise InputError("Fiber names can only use letters, spaces and hyphens, up to 30.")
    return key


def fiber_names(choice: str) -> frozenset[str]:
    """The fiber names a choice accepts. One typed in accepts only itself."""
    return FIBERS.get(choice) or frozenset({choice})


def has_fiber(fibers: frozenset[str], choice: str) -> bool:
    return bool(fibers & fiber_names(choice))


def check_fibers(choices: list[str], minimums: list[float]) -> list[FiberWant]:
    """Pair fiber choices with their least percentages, or explain what's wrong."""
    choices = [fiber_key(c) for c in choices]
    if len(choices) > MAX_FIBERS:
        raise InputError(f"Choose at most {MAX_FIBERS} fibers.")
    if len(set(choices)) < len(choices):
        raise InputError("Choose two different fibers.")
    if minimums and len(minimums) != len(choices):
        raise InputError("Give a percentage for each fiber, or none.")
    minimums = minimums or [0] * len(choices)
    if sum(minimums) > 100:
        raise InputError("The fiber percentages add up to more than 100%.")
    return list(zip(choices, minimums))


def fiber_fit(yarn: Yarn, wants: list[FiberWant]) -> bool | None:
    """Whether the yarn has every fiber wanted, or None if Ravelry doesn't say."""
    if not yarn.fibers:
        return None
    unknown = False
    for choice, minimum in wants:
        if not has_fiber(yarn.fibers, choice):
            return False
        if minimum:
            shares = [pct for name, pct in yarn.fiber_percents if name in fiber_names(choice)]
            if not shares or None in shares:
                unknown = True
            elif sum(shares) < minimum:
                return False
    return None if unknown else True


def total_yards(
    amount: float,
    unit: Unit,
    *,
    yarn: Yarn | None = None,
    weight: str | None = None,
    yards_per_skein: float | None = None,
) -> tuple[float, bool]:
    """Convert an amount to yards. The second value is True if it is an estimate."""
    if unit == "yards":
        return amount, False
    if unit == "meters":
        return amount * YARDS_PER_METER, False

    if unit == "skeins":
        per_skein = (yarn.yards if yarn else None) or yards_per_skein
        if per_skein:
            return amount * per_skein, False
        if yarn:
            raise InputError(
                "Ravelry doesn't list yards per skein for this yarn. "
                "Enter your amount in yards or meters."
            )
        raise InputError(
            "Skein sizes vary too much to guess. Enter the yards per skein, "
            "or weigh your yarn and enter grams."
        )

    if yarn:
        if yarn.yards and yarn.grams:
            return amount / yarn.grams * yarn.yards, False
        raise InputError(
            "Ravelry doesn't list enough detail to convert grams for this yarn. "
            "Enter your amount in yards or meters."
        )
    if weight is None:
        raise InputError("Choose a yarn weight.")
    return amount / 100 * WEIGHTS[weight].yards_per_100g, True


def find_candidates(
    patterns: list[Pattern],
    *,
    weight: str,
    crafts: set[str],
    yards: float,
    free_only: bool,
    skipped: Skipped,
    include: Collection[str] = (),
) -> list[Pattern]:
    """Keep patterns meeting every requirement except fiber, which needs yarn details.

    Worn patterns are kept only if they're for one of the age groups in `include`.
    Discontinued ones are never kept.
    """
    kept = []
    for p in patterns:
        if p.weight != weight or p.craft not in crafts or (free_only and not p.free):
            continue
        if not p.available:
            continue
        if p.worn and not p.age_groups & set(include):
            continue
        if not p.yards_min:
            skipped.unknown_yardage += 1
        elif p.yards_min <= yards:
            kept.append(p)
    return kept


def filter_fibers(
    patterns: list[Pattern],
    wants: list[FiberWant],
    suggested_yarns: Mapping[int, Yarn],
    skipped: Skipped,
) -> list[Pattern]:
    """Keep patterns with a suggested yarn that has every fiber wanted."""
    if not wants:
        return patterns
    kept = []
    for p in patterns:
        fits = [fiber_fit(y, wants) for y in _suggested(p, suggested_yarns)]
        if True in fits:
            kept.append(p)
        elif False not in fits:
            skipped.unknown_fiber += 1
    return kept


def rank(
    patterns: list[Pattern],
    *,
    yards: float,
    yarn: Yarn | None,
    fiber_choices: list[str],
    suggested_yarns: Mapping[int, Yarn],
    today: date,
) -> list[Match]:
    """Score every pattern and sort best match first.

    With a specific yarn, patterns that suggest it come first, each group best match first.
    """
    matches = [
        _score(p, yards, yarn, fiber_choices, _suggested(p, suggested_yarns), today)
        for p in patterns
    ]
    return sorted(
        matches,
        key=lambda m: (not suggests(m.pattern, yarn), -m.score, -m.pattern.projects, m.pattern.name),
    )


def suggests(p: Pattern, yarn: Yarn | None) -> bool:
    """True if the pattern suggests this yarn."""
    return bool(yarn) and yarn.id in p.yarn_ids


def popularity(p: Pattern, today: date) -> float:
    """Points for what Ravelry members have done, from 0 to POINTS_POPULARITY."""

    def share(points: float, count: int, full: int) -> float:
        return points * min(1.0, math.log1p(count) / math.log1p(full))

    # Spread evenly since the pattern was added, half its projects are this old or more.
    years = max(0, (today - p.added).days) / 365.25 / 2 if p.added else 0
    total = (
        share(PROJECTS_SHARE, p.projects, PROJECTS_FULL) * 0.5 ** (years / HALF_LIFE_YEARS)
        + share(FAVORITES_SHARE, p.favorites, FAVORITES_FULL)
        + share(QUEUES_SHARE, p.queued, QUEUES_FULL)
        + share(COMMENTS_SHARE, p.comments, COMMENTS_FULL)
    )
    return min(POINTS_POPULARITY, total)


def is_sized(categories: Collection[str]) -> bool:
    """True if any category, like 'clothing/sweater/pullover', comes in sizes."""
    return any(c == a or c.startswith(a + "/") for c in categories for a in SIZED)


def use_points(used: float) -> float:
    """Share of the yarn-use points, 0 to 1, for using this share of your yarn."""
    if used <= IDEAL_USE:
        return used / IDEAL_USE
    return 1 - (1 - POINTS_AT_FULL_USE) * (used - IDEAL_USE) / (1 - IDEAL_USE)


def _suggested(p: Pattern, yarns: Mapping[int, Yarn]) -> list[Yarn]:
    return [yarns[i] for i in p.yarn_ids if i in yarns]


def _similarity(
    p: Pattern, yarn: Yarn | None, fiber_choices: list[str], suggested: list[Yarn]
) -> float | None:
    """How close the pattern's suggested yarn is, 0 to 1, or None if there's no basis."""
    if yarn:
        if yarn.id in p.yarn_ids:
            return 1.0
        best = 0.0
        for other in suggested:
            same_brand = bool(yarn.brand) and yarn.brand.lower() == other.brand.lower()
            union = yarn.fibers | other.fibers
            shared = len(yarn.fibers & other.fibers) / len(union) if union else 0.0
            best = max(best, 0.4 * same_brand + 0.4 * shared)
        return best
    if fiber_choices:
        found = {c for c in fiber_choices for y in suggested if has_fiber(y.fibers, c)}
        return len(found) / len(set(fiber_choices))
    return None


def _score(
    p: Pattern,
    yards: float,
    yarn: Yarn | None,
    fiber_choices: list[str],
    suggested: list[Yarn],
    today: date,
) -> Match:
    smallest = p.yards_min or 0.0
    largest = max(p.yards_max or smallest, smallest)
    if p.sized:
        all_sizes: bool | None = largest <= yards
        used = (largest if all_sizes else smallest) / yards
    else:
        # Sizes don't matter, so judge it by whichever version suits your yarn best.
        all_sizes = None
        used = max((y / yards for y in (smallest, largest) if y <= yards), key=use_points)

    score = POINTS_YARN_USED * use_points(used) + popularity(p, today)
    possible = 100
    if p.sized:
        score += POINTS_ALL_SIZES * all_sizes
    else:
        possible -= POINTS_ALL_SIZES
    similarity = _similarity(p, yarn, fiber_choices, suggested)
    if similarity is None:
        possible -= POINTS_SIMILARITY
    else:
        score += POINTS_SIMILARITY * similarity
    score *= 100 / possible
    if p.print_only:
        score = max(0.0, score - POINTS_OFF_PRINT_ONLY)

    percent = round(used * 100)
    if all_sizes is False:
        reason = f"Smallest size uses {percent}% of your yarn, larger sizes may need more"
    elif all_sizes and largest > smallest:
        reason = f"Uses up to {percent}% of your yarn, all sizes fit"
    else:
        reason = f"Uses {percent}% of your yarn"
    if yarn and yarn.id in p.yarn_ids:
        reason += ", suggests your yarn"
    if not p.available:
        reason += ", discontinued"
    elif p.print_only:
        reason += ", in print only"
    return Match(p, round(score), all_sizes, reason)
