from datetime import date

import pytest

from app.matching import (
    InputError as _InputError,
    POINTS_OFF_PRINT_ONLY,
    POINTS_POPULARITY,
    InputError,
    Pattern,
    Skipped,
    Yarn,
    filter_fibers,
    find_candidates,
    check_fibers,
    fiber_fit,
    is_sized,
    popularity,
    rank,
    total_yards,
    use_points,
)

WOOL = frozenset({"wool"})
MY_YARN = Yarn(1, "Hillside", "Sample Mills", "worsted", yards=220, grams=100, fibers=WOOL)


def pat(id=10, low=200, high=None, **kw):
    kw.setdefault("craft", "knitting")
    kw.setdefault("weight", "worsted")
    return Pattern(id, f"Pattern {id}", yards_min=low, yards_max=high or low, **kw)


@pytest.mark.parametrize(
    ("amount", "unit", "expected"),
    [(300, "yards", 300), (100, "meters", 109.36), (2.5, "skeins", 550), (50, "grams", 110)],
)
def test_known_yarn_converts_exactly(amount, unit, expected):
    yards, estimated = total_yards(amount, unit, yarn=MY_YARN)
    assert yards == pytest.approx(expected)
    assert not estimated


@pytest.mark.parametrize("unit", ["skeins", "grams"])
def test_yarn_without_figures_asks_for_length(unit):
    with pytest.raises(InputError, match="yards or meters"):
        total_yards(2, unit, yarn=Yarn(4, "Mystery"))


def test_unknown_brand_grams_are_an_estimate():
    assert total_yards(200, "grams", weight="worsted") == (420, True)


def test_unknown_brand_skeins_need_yards_per_skein():
    assert total_yards(2, "skeins", weight="worsted", yards_per_skein=180) == (360, False)
    with pytest.raises(InputError, match="enter grams"):
        total_yards(2, "skeins", weight="worsted")


def test_grams_need_a_yarn_or_weight():
    with pytest.raises(InputError):
        total_yards(100, "grams")


def candidates(patterns, yards=200.0, **kw):
    skipped = Skipped()
    args = {"weight": "worsted", "crafts": {"knitting"}, "free_only": False, **kw}
    kept = find_candidates(patterns, yards=yards, skipped=skipped, **args)
    return [p.id for p in kept], skipped


def test_fit_boundary_is_inclusive():
    assert candidates([pat(1, 200), pat(2, 200.1)])[0] == [1]


def test_candidates_must_meet_every_requirement():
    patterns = [
        pat(1, free=True),
        pat(2),
        pat(3, craft="crochet", free=True),
        pat(4, weight="dk", free=True),
        pat(5, weight=None, free=True),
    ]
    assert candidates(patterns, free_only=True)[0] == [1]


def test_unknown_yardage_is_counted_only_for_otherwise_relevant_patterns():
    kept, skipped = candidates([pat(1, None), pat(2, None, craft="crochet")])
    assert kept == []
    assert skipped.unknown_yardage == 1


TODAY = date(2026, 1, 1)


def ranked(patterns, yards=660.0, yarn=None, fibers=(), suggested=None):
    skipped = Skipped()
    wants = [(f, 0) if isinstance(f, str) else f for f in fibers]
    suggested = suggested or {}
    result = rank(
        filter_fibers(patterns, wants, suggested, skipped),
        yards=yards,
        yarn=yarn,
        fiber_choices=[f for f, _ in wants],
        suggested_yarns=suggested,
        today=TODAY,
    )
    return result, skipped


def test_multiple_results_are_sorted_best_match_first():
    matches, _ = ranked([pat(1, 150), pat(2, 600), pat(3, 400)])
    assert [m.pattern.id for m in matches] == [2, 3, 1]
    assert [m.score for m in matches] == sorted((m.score for m in matches), reverse=True)


def test_patterns_for_the_exact_yarn_beat_brand_and_fiber_matches():
    suggested = {
        1: MY_YARN,
        2: Yarn(2, "Same brand", "sample mills", fibers=WOOL),
        3: Yarn(3, "Other", "Other Yarns", fibers=frozenset({"acrylic"})),
    }
    patterns = [pat(30, yarn_ids=(3,)), pat(20, yarn_ids=(2,)), pat(10, yarn_ids=(1,))]
    matches, _ = ranked(patterns, yarn=MY_YARN, suggested=suggested)
    assert [m.pattern.id for m in matches] == [10, 20, 30]
    assert "suggests your yarn" in matches[0].reason


def test_apparel_sizes_are_checked_and_explained():
    patterns = [pat(1, 300, 600), pat(2, 600, 1200), pat(3, 330)]
    matches, _ = ranked([pat(m.id, m.yards_min, m.yards_max, categories=("clothing/sweater",)) for m in patterns])
    reasons = {m.pattern.id: (m.all_sizes, m.reason) for m in matches}
    assert reasons[1] == (True, "Uses up to 91% of your yarn, all sizes fit")
    assert reasons[2][0] is False
    assert reasons[2][1].startswith("Smallest size uses 91%")
    assert reasons[3] == (True, "Uses 50% of your yarn")


def test_sizes_are_not_checked_for_other_patterns():
    matches, _ = ranked([pat(1, 300, 600), pat(2, 560, 1200), pat(3, 330)])
    reasons = {m.pattern.id: (m.all_sizes, m.reason) for m in matches}
    assert reasons[1] == (None, "Uses 91% of your yarn")
    assert reasons[2] == (None, "Uses 85% of your yarn")
    assert reasons[3] == (None, "Uses 50% of your yarn")


def test_other_patterns_use_the_version_that_suits_the_yarn_best():
    (match,), _ = ranked([pat(1, 300, 561)])  # both fit; 561 yards is 85%
    assert match.reason == "Uses 85% of your yarn"


def test_using_85_percent_of_the_yarn_is_ideal():
    assert use_points(0.85) == 1
    assert use_points(0.425) == pytest.approx(0.5)
    assert use_points(1.0) == pytest.approx(0.5)
    assert use_points(0.92) > use_points(0.6)
    matches, _ = ranked([pat(1, 660), pat(2, 561), pat(3, 450)])
    assert [m.pattern.id for m in matches] == [2, 3, 1]


def test_all_sizes_fitting_counts_only_for_apparel():
    one, both = pat(1, 561, 561), pat(2, 561, 2000)
    assert ranked([one])[0][0].score == ranked([both])[0][0].score
    worn = [pat(1, 561, 561, categories=("clothing/sweater",)), pat(2, 561, 2000, categories=("clothing/sweater",))]
    assert [m.pattern.id for m in ranked(worn)[0]] == [1, 2]


@pytest.mark.parametrize(
    ("categories", "worn"),
    [
        (["clothing/sweater/pullover"], True),
        (["clothing"], True),
        (["accessories/hat/beanie-toque"], True),
        (["accessories/neck-torso/scarf"], True),
        (["accessories/bag/purse"], False),
        (["home/blanket/throw"], False),
        (["toysandhobbies/softies/animal", "accessories/hands/mittens"], True),
        (["clothingish"], False),
        ([], False),
    ],
)
def test_sized_categories(categories, worn):
    assert is_sized(categories) is worn


LOVED = {"projects": 10**6, "favorites": 10**6, "queued": 10**6, "comments": 10**6}


def test_perfect_match_scores_100_with_or_without_a_known_yarn():
    for categories in (("clothing/sweater",), ()):
        perfect = pat(1, 561, yarn_ids=(1,), categories=categories, **LOVED)
        assert ranked([perfect])[0][0].score == 100
        assert ranked([perfect], yarn=MY_YARN)[0][0].score == 100


def test_ratings_do_not_affect_the_score():
    loved, hated = pat(1, rating=5, rating_count=10**6), pat(2, rating=1, rating_count=10**6)
    assert popularity(loved, TODAY) == popularity(hated, TODAY) == 0


def test_popularity_is_capped():
    assert popularity(pat(1, **LOVED), TODAY) == pytest.approx(POINTS_POPULARITY)
    # So no amount of popularity makes up for a much worse fit.
    matches, _ = ranked([pat(1, 100, **LOVED), pat(2, 561)])
    assert [m.pattern.id for m in matches] == [2, 1]


def test_projects_count_most_then_other_actions():
    gain = {
        action: popularity(pat(1, **{action: 10**6}), TODAY)
        for action in ("projects", "favorites", "queued", "comments")
    }
    assert sorted(gain, key=gain.get, reverse=True) == [
        "projects",
        "favorites",
        "queued",
        "comments",
    ]
    assert gain["projects"] > sum(gain.values()) - gain["projects"]


def test_projects_count_less_the_longer_they_have_had_to_build_up():
    def points(added):
        return popularity(pat(1, projects=10**6, added=added), TODAY)

    new = points(TODAY)
    assert points(date(2016, 1, 1)) == pytest.approx(new / 2, rel=0.01)  # projects ~5 years old
    assert points(date(2006, 1, 1)) == pytest.approx(new / 4, rel=0.01)
    assert points(None) == new
    assert points(date(2030, 1, 1)) == new  # a mistyped future date


def test_other_actions_do_not_fade():
    def points(added):
        return popularity(pat(1, favorites=900, queued=900, comments=90, added=added), TODAY)

    assert points(date(2000, 1, 1)) == points(TODAY)


def test_newer_popularity_wins_a_tie():
    patterns = [pat(1, projects=2000, added=date(2010, 1, 1)), pat(2, projects=2000, added=date(2024, 1, 1))]
    matches, _ = ranked(patterns)
    assert [m.pattern.id for m in matches] == [2, 1]


def yarn_of(id, *fibers):
    """A yarn with (name, percentage) fibers."""
    return Yarn(id, "y", fibers=frozenset(f for f, _ in fibers), fiber_percents=tuple(fibers))


def test_fiber_filter_needs_every_fiber_and_counts_unknowns():
    suggested = {
        1: yarn_of(1, ("merino", 80), ("silk", 20)),
        2: yarn_of(2, ("merino", 100)),
        3: Yarn(3, "c"),
    }
    patterns = [pat(i, yarn_ids=(i,)) for i in (1, 2, 3)] + [pat(4)]
    matches, skipped = ranked(patterns, fibers=["wool", "silk"], suggested=suggested)
    assert [m.pattern.id for m in matches] == [1]
    assert skipped.unknown_fiber == 2


def test_fiber_percentages_are_minimums():
    blend = yarn_of(1, ("wool", 50), ("merino", 20), ("silk", 30))
    assert fiber_fit(blend, [("wool", 70)]) is True  # wool includes merino
    assert fiber_fit(blend, [("wool", 75)]) is False
    assert fiber_fit(blend, [("wool", 70), ("silk", 30)]) is True
    assert fiber_fit(blend, [("silk", 35)]) is False
    assert fiber_fit(blend, [("cotton", 0)]) is False


def test_unknown_percentages_are_unknown_not_a_mismatch():
    vague = yarn_of(1, ("wool", None), ("silk", None))
    assert fiber_fit(vague, [("wool", 0)]) is True
    assert fiber_fit(vague, [("wool", 50)]) is None
    assert fiber_fit(vague, [("cotton", 50)]) is False
    assert fiber_fit(Yarn(2, "z"), [("wool", 0)]) is None


@pytest.mark.parametrize(
    ("choices", "minimums", "message"),
    [
        (["wool", "silk", "alpaca"], [], "at most 2"),
        (["wool", "wool"], [], "two different"),
        (["wool", "silk"], [50], "each fiber"),
        (["wool", "silk"], [60, 50], "more than 100%"),
    ],
)
def test_fiber_choices_are_checked(choices, minimums, message):
    with pytest.raises(_InputError, match=message):
        check_fibers(choices, minimums)


def test_fiber_choices_pair_with_percentages():
    assert check_fibers(["wool", "silk"], [60, 40]) == [("wool", 60), ("silk", 40)]
    assert check_fibers([" Baby  Alpaca"], []) == [("baby alpaca", 0)]
    with pytest.raises(_InputError, match="two different"):
        check_fibers(["Yak", "yak"], [])
    with pytest.raises(_InputError, match="letters"):
        check_fibers(["x"], [])


def test_a_typed_fiber_matches_only_itself():
    assert fiber_fit(yarn_of(1, ("yak", 40), ("wool", 60)), [("yak", 30)]) is True
    assert fiber_fit(yarn_of(1, ("wool", 100)), [("yak", 0)]) is False
    assert check_fibers(["wool"], []) == [("wool", 0)]


SWEATER = ("clothing/sweater/pullover",)


def test_discontinued_patterns_are_left_out_unless_asked_for():
    patterns = [pat(1), pat(2, available=False)]
    assert candidates(patterns)[0] == [1]
    assert candidates(patterns, discontinued=True)[0] == [1, 2]


def test_print_only_patterns_lose_points():
    download, book = pat(1, 561), pat(2, 561, downloadable=False)
    (a,), _ = ranked([download])
    (b,), _ = ranked([book])
    assert a.score - b.score == POINTS_OFF_PRINT_ONLY
    assert b.reason == "Uses 85% of your yarn, in print only"
    (gone,), _ = ranked([pat(3, 561, available=False, downloadable=False)])
    assert gone.score == a.score  # not print only: it can't be bought at all
    assert gone.reason == "Uses 85% of your yarn, discontinued"
    (poor,), _ = ranked([pat(4, 10, downloadable=False)], yards=10**6)
    assert poor.score == 0


def test_apparel_and_accessories_are_left_out_by_default():
    patterns = [
        pat(1, categories=SWEATER),
        pat(2, categories=("accessories/bag/purse",)),
        pat(3, categories=("home/blanket",)),
        pat(4),
        pat(5, categories=("accessories/headwear", "home/decorative")),  # also decor
        pat(6, categories=("pet/pet-clothing",)),
    ]
    assert candidates(patterns)[0] == [3, 4, 5, 6]


@pytest.mark.parametrize(
    ("include", "kept"),
    [
        ({"baby"}, [1, 2, 9]),
        ({"child"}, [2, 3, 9]),
        ({"adult"}, [3, 4, 9]),
        ({"baby", "adult"}, [1, 2, 3, 4, 9]),
    ],
)
def test_apparel_is_kept_for_the_ages_ticked(include, kept):
    patterns = [
        pat(1, categories=SWEATER, ages=frozenset({"newborn-size"})),
        pat(2, categories=SWEATER, ages=frozenset({"baby", "toddler"})),
        pat(3, categories=SWEATER, ages=frozenset({"teen", "adult"})),
        pat(4, categories=SWEATER),  # no age tag: adult
        pat(9, categories=("home/blanket",)),
    ]
    assert candidates(patterns, include=include)[0] == kept


def test_merino_choice_does_not_accept_plain_wool():
    matches, _ = ranked([pat(1, yarn_ids=(1,))], fibers=["merino"], suggested={1: MY_YARN})
    assert matches == []
