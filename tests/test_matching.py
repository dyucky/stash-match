import pytest

from app.matching import (
    InputError,
    Pattern,
    Skipped,
    Yarn,
    find_candidates,
    rank,
    total_yards,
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


def ranked(patterns, yards=660.0, yarn=None, fibers=(), suggested=None):
    skipped = Skipped()
    result = rank(
        patterns,
        yards=yards,
        yarn=yarn,
        fiber_choices=list(fibers),
        suggested_yarns=suggested or {},
        skipped=skipped,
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


def test_sizes_are_explained():
    matches, _ = ranked([pat(1, 300, 600), pat(2, 600, 1200), pat(3, 330)])
    reasons = {m.pattern.id: (m.all_sizes, m.reason) for m in matches}
    assert reasons[1] == (True, "Uses up to 91% of your yarn, all sizes fit")
    assert reasons[2][0] is False
    assert reasons[2][1].startswith("Smallest size uses 91%")
    assert reasons[3] == (True, "Uses 50% of your yarn")


def test_perfect_match_scores_100_with_or_without_a_known_yarn():
    perfect = pat(1, 660, rating=5, rating_count=10**9, yarn_ids=(1,))
    assert ranked([perfect])[0][0].score == 100
    assert ranked([perfect], yarn=MY_YARN)[0][0].score == 100


def test_a_few_top_ratings_do_not_beat_many_good_ones():
    few = pat(1, rating=5, rating_count=1)
    many = pat(2, rating=4.7, rating_count=5000)
    assert [m.pattern.id for m in ranked([few, many])[0]] == [2, 1]


def test_fiber_filter_keeps_any_chosen_fiber_and_counts_unknowns():
    suggested = {
        1: Yarn(1, "a", fibers=frozenset({"merino"})),
        2: Yarn(2, "b", fibers=frozenset({"acrylic"})),
        3: Yarn(3, "c"),
    }
    patterns = [pat(i, yarn_ids=(i,)) for i in (1, 2, 3)] + [pat(4)]
    matches, skipped = ranked(patterns, fibers=["wool", "silk"], suggested=suggested)
    assert [m.pattern.id for m in matches] == [1]
    assert skipped.unknown_fiber == 2


def test_merino_choice_does_not_accept_plain_wool():
    matches, _ = ranked([pat(1, yarn_ids=(1,))], fibers=["merino"], suggested={1: MY_YARN})
    assert matches == []
