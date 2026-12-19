import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import COOKIE
from app.config import Settings
from app.main import app, get_client
from app.ravelry import RavelryClient

from .fake_ravelry import FakeRavelry, pattern


@pytest.fixture
def site(state, quick_hash):
    def use(fake=None, settings=Settings("sample-user", "sample-pass"), user="owner"):
        client = RavelryClient(settings, transport=fake or FakeRavelry())
        app.dependency_overrides[get_client] = lambda: client
        token = state.accounts.sign_in(user, "sample")
        if token is None:
            state.accounts.create(user, "sample")
            token = state.accounts.sign_in(user, "sample")
        return TestClient(app, cookies={COOKIE: token})

    yield use
    app.dependency_overrides.clear()


def search(site, **params):
    return site.get("/api/patterns", params={"amount": 3, "unit": "skeins", **params})


def names(response):
    assert response.status_code == 200, response.text
    return [m["name"] for m in response.json()["matches"]]


def test_page_and_options_load(site):
    page = site().get("/")
    assert page.status_code == 200 and "Stash Match" in page.text
    options = site().get("/api/options").json()
    assert options["weights"][0]["value"] == "lace"
    assert options["weights"][-1]["value"] == "jumbo"
    assert "wool" in options["fibers"]


def test_yarn_search_and_fiber_filter(site):
    http = site()
    assert len(http.get("/api/yarns", params={"q": "sample"}).json()["yarns"]) == 4
    merino = http.get("/api/yarns", params={"q": "sample", "fiber": "merino"}).json()["yarns"]
    assert [y["name"] for y in merino] == ["Meadow Merino"]


def test_apparel_needs_an_age_ticked(site):
    http = site()
    assert not {"Big Cardigan", "Baby Cardigan"} & set(names(search(http, yarn_id=1)))
    baby = set(names(search(http, yarn_id=1, include="baby")))
    assert "Baby Cardigan" in baby and "Big Cardigan" not in baby
    assert "Small Hat" in baby  # not worn: no categories


def test_a_typed_fiber_that_finds_patterns_is_offered_after(site):
    fake = FakeRavelry()
    http = site(fake)
    assert http.get("/api/options").json()["saved_fibers"] == []
    response = search(http, weight="worsted", amount=300, unit="grams", fiber=" Acrylic ", include="adult")
    assert names(response) == ["Crochet Shawl"]  # "acrylic" is listed already, so not saved
    search(http, yarn_id=1, fiber="Yak  Down")  # Ravelry returns patterns; none use yak
    search(http, yarn_id=1, fiber="yak down")
    assert http.get("/api/options").json()["saved_fibers"] == ["yak down"]
    request = [r for r in fake.requests if "fibertype" in r.url.params][-1]
    assert request.url.params["fibertype"] == "yak-down"


@pytest.mark.parametrize("fake", [FakeRavelry(status=500), FakeRavelry(patterns=[])])
def test_a_typed_fiber_that_finds_nothing_is_not_saved(site, fake):
    http = site(fake)
    response = search(http, weight="worsted", unit="yards", amount=300, fiber="xyzzy")
    assert response.status_code == 400
    assert "no patterns with “xyzzy”. Try another spelling" in response.json()["detail"]
    assert http.get("/api/options").json()["saved_fibers"] == []
    assert http.get("/api/history").json()["searches"] == []


def test_other_ravelry_errors_are_not_blamed_on_the_fiber(site):
    response = search(site(FakeRavelry(status=500)), weight="worsted", unit="yards", amount=300, fiber="wool")
    assert response.status_code == 502


def test_discontinued_and_print_only_patterns(site):
    gone = {"pattern_not_available": True}
    shop = {"pattern_not_available": False, "pattern_source": {"out_of_print": False}}
    patterns = [
        pattern(1, "Download Hat", 500, downloadable=True, printings=[shop]),
        pattern(2, "Book Hat", 500, downloadable=False, printings=[shop]),
        pattern(3, "Lost Hat", 500, downloadable=True, printings=[gone]),
    ]
    http = site(FakeRavelry(patterns=patterns))
    shown = search(http, yarn_id=1).json()["matches"]
    assert [(m["name"], m["print_only"]) for m in shown] == [("Download Hat", False), ("Book Hat", True)]
    assert shown[0]["score"] - shown[1]["score"] == 10
    assert shown[1]["reason"].endswith(", in print only")


def test_fibers_with_percentages(site):
    http = site()
    found = search(http, weight="worsted", amount=300, unit="grams", fiber=["acrylic", "wool"])
    assert names(found) == ["Crochet Shawl"]
    enough = {"fiber": ["acrylic", "wool"], "fiber_min": [60, 30]}
    assert names(search(http, weight="worsted", amount=300, unit="grams", **enough)) == ["Crochet Shawl"]
    too_much = {"fiber": ["acrylic", "wool"], "fiber_min": [60, 40]}
    assert names(search(http, weight="worsted", amount=300, unit="grams", **too_much)) == []
    yarns = http.get("/api/yarns", params={"q": "sample", "fiber": "wool", "fiber_min": 50}).json()["yarns"]
    assert [y["name"] for y in yarns] == ["Hillside Worsted", "Meadow Merino"]


def test_known_yarn_returns_multiple_sorted_matches(site):
    response = search(site(), yarn_id=1, include="adult")
    data = response.json()
    assert data["yards"] == 660 and not data["estimated"]
    assert names(response)[0] == "Big Cardigan"
    assert set(names(response)) == {
        "Big Cardigan",
        "Small Hat",
        "Graded Pullover",
        "Crochet Shawl",
        "Unknown Yarn Cowl",
    }
    # Patterns suggesting the yarn come first, then the rest, each best match first.
    own = [m for m in data["matches"] if "suggests your yarn" in m["reason"]]
    assert data["for_yarn"] == len(own) and 0 < len(own) < len(data["matches"])
    assert data["matches"][: len(own)] == own
    for group in (own, data["matches"][len(own) :]):
        scores = [m["score"] for m in group]
        assert scores == sorted(scores, reverse=True)
    assert data["skipped_unknown_yardage"] == 1
    best = data["matches"][0]
    assert (best["projects"], best["favorites"], best["queued"]) == (1200, 3400, 56)


def test_craft_and_free_filters(site):
    assert names(search(site(), yarn_id=1, craft="crochet")) == ["Crochet Shawl"]
    assert set(names(search(site(), yarn_id=1, free_only=True))) == {"Small Hat", "Crochet Shawl"}


def test_unknown_brand_with_fiber(site):
    response = search(site(), weight="worsted", amount=300, unit="grams", fiber="acrylic")
    assert names(response) == ["Crochet Shawl"]
    assert response.json()["estimated"]
    assert response.json()["skipped_unknown_fiber"] == 1


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({}, "Pick a yarn"),
        ({"yarn_id": 1, "weight": "dk"}, "Pick a yarn"),
        ({"yarn_id": 4}, "doesn't list a weight"),
        ({"weight": "dk"}, "yards per skein"),
        ({"yarn_id": 1, "amount": 0}, "greater than zero"),
        ({"yarn_id": 1, "amount": "inf"}, "greater than zero"),
        ({"yarn_id": 1, "fiber": "st33l"}, "letters, spaces and hyphens"),
        ({"yarn_id": 1, "fiber": ["wool", "wool"]}, "two different"),
        ({"yarn_id": 1, "fiber": ["wool", "silk"], "fiber_min": [70, 40]}, "more than 100%"),
        ({"yarn_id": 1, "fiber": "wool", "fiber_min": 101}, "Check the value"),
        ({"yarn_id": 1, "include": "teen"}, "Check the value"),
    ],
)
def test_bad_input_gets_a_plain_message(site, params, message):
    response = search(site(), **params)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_missing_credentials_message(site):
    response = site(settings=Settings()).get("/api/yarns", params={"q": "sample"})
    assert response.status_code == 503
    assert ".env" in response.json()["detail"]


def test_credentials_never_reach_the_browser(site):
    good = site()
    bodies = [good.get("/api/yarns", params={"q": "sample"}).text, search(good, yarn_id=1).text]
    rejected = search(site(FakeRavelry(status=401)), yarn_id=1)
    assert rejected.status_code == 502
    for text in [*bodies, rejected.text]:
        assert "sample-user" not in text and "sample-pass" not in text


def test_searches_are_saved_with_their_results(site):
    http = site()
    shown = search(http, yarn_id=1, fiber="wool").json()
    assert shown.pop("saved") is True
    search(http, weight="worsted", unit="yards", amount=1)  # no matches, still saved

    listed = http.get("/api/history").json()
    assert [s["match_count"] for s in listed["searches"]] == [0, len(shown["matches"])]
    assert listed["more"] is False
    first = listed["searches"][1]
    assert first["search"] == {
        "amount": 3.0,
        "unit": "skeins",
        "yarn": "Sample Mills Hillside Worsted",
        "weight": "Worsted",
        "craft": "both",
        "fibers": ["wool"],
        "fiber_min": [0],
        "include": [],
        "free_only": False,
    }
    # Reopening must not need Ravelry.
    offline = site(FakeRavelry(status=500))
    assert offline.get(f"/api/history/{first['id']}").json()["results"] == shown


def test_failed_searches_are_not_saved(site):
    http = site(FakeRavelry(status=500))
    search(http, yarn_id=1)
    assert http.get("/api/history").json() == {"searches": [], "more": False}


def test_history_pages_newest_first(site):
    http = site()
    for amount in (1, 2, 3):
        search(http, weight="dk", unit="yards", amount=amount)
    page = http.get("/api/history", params={"limit": 2}).json()
    assert [s["search"]["amount"] for s in page["searches"]] == [3, 2] and page["more"]
    rest = http.get("/api/history", params={"before": page["searches"][-1]["id"]}).json()
    assert [s["search"]["amount"] for s in rest["searches"]] == [1] and not rest["more"]


def test_unknown_saved_search_is_404(site):
    response = site().get("/api/history/99")
    assert response.status_code == 404 and "doesn't exist" in response.json()["detail"]


def test_failing_to_save_does_not_lose_results(site, state, monkeypatch):
    def fail(*args):
        raise sqlite3.OperationalError("disk full")

    http = site()
    monkeypatch.setattr(state.history, "save", fail)
    response = search(http, yarn_id=1)
    assert names(response) and response.json()["saved"] is False

    monkeypatch.setattr(state.history, "list", fail)
    failed = http.get("/api/history")
    assert failed.status_code == 500 and "disk full" not in failed.text


def test_accounts_cannot_see_each_others_data(site):
    owner = site()
    search(owner, yarn_id=1)
    saved = owner.get("/api/history").json()["searches"][0]["id"]

    other = site(user="friend")
    assert other.get("/api/history").json()["searches"] == []
    assert other.get(f"/api/history/{saved}").status_code == 404


def test_a_fiber_that_cant_be_saved_still_shows_results(site, state, monkeypatch):
    def broken(name):
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(state.fibers, "add", broken)
    response = search(site(), yarn_id=1, fiber="yak")
    assert response.status_code == 200
