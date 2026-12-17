"""Yarn arithmetic, fit rules and scoring. Pure functions: no network, no framework."""

from __future__ import annotations

from dataclasses import dataclass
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
POINTS_YARN_USED = 50
POINTS_SIMILARITY = 25
POINTS_ALL_SIZES = 15
POINTS_RATING = 10

# A pattern with few ratings is pulled towards this average.
TYPICAL_RATING = 3.5
TYPICAL_RATING_VOTES = 10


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
    photo: str | None = None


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
    # How much Ravelry members use it. Shown, but not part of the score.
    projects: int = 0
    favorites: int = 0
    queued: int = 0
    free: bool = False
    photo: str | None = None
    url: str = ""
    yarn_ids: tuple[int, ...] = ()  # yarns the pattern suggests


@dataclass(frozen=True)
class Match:
    pattern: Pattern
    score: int
    all_sizes: bool
    reason: str


@dataclass
class Skipped:
    """Why candidates were left out because Ravelry's data was incomplete."""

    unknown_yardage: int = 0
    unknown_fiber: int = 0


def has_fiber(fibers: frozenset[str], choice: str) -> bool:
    return bool(fibers & FIBERS[choice])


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
) -> list[Pattern]:
    """Keep patterns meeting every requirement except fiber, which needs yarn details."""
    kept = []
    for p in patterns:
        if p.weight != weight or p.craft not in crafts or (free_only and not p.free):
            continue
        if not p.yards_min:
            skipped.unknown_yardage += 1
        elif p.yards_min <= yards:
            kept.append(p)
    return kept


def rank(
    patterns: list[Pattern],
    *,
    yards: float,
    yarn: Yarn | None,
    fiber_choices: list[str],
    suggested_yarns: dict[int, Yarn],
    skipped: Skipped,
) -> list[Match]:
    """Apply the fiber filter, score what's left, and sort best match first."""
    matches = []
    for p in patterns:
        suggested = [suggested_yarns[i] for i in p.yarn_ids if i in suggested_yarns]
        if fiber_choices:
            known = [y for y in suggested if y.fibers]
            if not known:
                skipped.unknown_fiber += 1
                continue
            if not any(has_fiber(y.fibers, c) for y in known for c in fiber_choices):
                continue
        matches.append(_score(p, yards, yarn, fiber_choices, suggested))
    return sorted(matches, key=lambda m: (-m.score, -m.pattern.rating_count, m.pattern.name))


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
) -> Match:
    smallest = p.yards_min or 0.0
    largest = max(p.yards_max or smallest, smallest)
    all_sizes = largest <= yards
    used = (largest if all_sizes else smallest) / yards

    rating = (p.rating * p.rating_count + TYPICAL_RATING * TYPICAL_RATING_VOTES) / (
        p.rating_count + TYPICAL_RATING_VOTES
    )
    score = (
        POINTS_YARN_USED * used + POINTS_ALL_SIZES * all_sizes + POINTS_RATING * rating / 5
    )
    similarity = _similarity(p, yarn, fiber_choices, suggested)
    if similarity is None:
        score *= 100 / (100 - POINTS_SIMILARITY)
    else:
        score += POINTS_SIMILARITY * similarity

    percent = round(used * 100)
    if not all_sizes:
        reason = f"Smallest size uses {percent}% of your yarn, larger sizes may need more"
    elif largest > smallest:
        reason = f"Uses up to {percent}% of your yarn, all sizes fit"
    else:
        reason = f"Uses {percent}% of your yarn"
    if yarn and yarn.id in p.yarn_ids:
        reason += ", suggests your yarn"
    return Match(p, round(score), all_sizes, reason)
