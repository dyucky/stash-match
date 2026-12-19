from datetime import date

import httpx
import pytest

from app.config import Settings, load_settings
from app.ravelry import RavelryClient, RavelryError, parse_pattern, parse_yarn

from .fake_ravelry import FakeRavelry, pattern

SETTINGS = Settings("sample-user", "sample-pass")


def make(fake=None, **kw):
    fake = fake or FakeRavelry()
    return RavelryClient(SETTINGS, transport=fake, **kw), fake


def test_ids_are_joined_with_a_literal_plus():
    client, fake = make()
    assert list(client.yarns([1, 2, 1])) == [1, 2]
    assert fake.requests[0].url.raw_path == b"/yarns.json?ids=1+2"


def test_long_id_lists_are_split():
    client, fake = make()
    client.yarns(range(1, 121))
    assert len(fake.requests) == 3


def test_requests_use_basic_auth():
    client, fake = make()
    client.yarns([1])
    assert fake.requests[0].headers["authorization"].startswith("Basic ")


def test_yarn_search_lists_brand_matches_first_with_fibers():
    client, _ = make()
    found = client.search_yarns("other")
    assert found[0].brand == "Other Yarns"
    assert found[0].fibers == {"acrylic", "wool"}
    assert found[0].fiber_percents == (("acrylic", 70), ("wool", 30))


def test_each_craft_is_searched_separately_with_every_filter():
    client, fake = make()
    found = client.patterns(
        weight="worsted",
        crafts=["knitting", "crochet"],
        yards=659.5,
        fibers=["wool", "silk"],
        free_only=True,
    )
    searches = [r.url.params for r in fake.requests if r.url.path.endswith("search.json")]
    assert sorted(s["craft"] for s in searches) == ["crochet"] * 2 + ["knitting"] * 2
    assert {s["weight"] for s in searches} == {"worsted"}
    assert {s["yardage"] for s in searches} == {"330|660", "1|660"}
    assert {s["fibertype"] for s in searches} == {"merino|wool+silk"}  # (wool or merino) and silk
    assert {s["availability"] for s in searches} == {"free+-discontinued"}
    assert {s["pc"] for s in searches} == {"-clothing+-accessories"}  # no apparel by default
    assert len({p.id for p in found}) == len(found)


@pytest.mark.parametrize(
    ("include", "fit"),
    [({"baby", "child"}, "baby|child|newborn-size|preemie|teen|toddler"), ({"baby", "adult"}, None)],
)
def test_apparel_is_searched_separately_for_the_ages_chosen(include, fit):
    client, fake = make()
    client.patterns(weight="worsted", crafts=["knitting"], yards=600, include=include)
    searches = [r.url.params for r in fake.requests if r.url.path.endswith("search.json")]
    worn = [s for s in searches if s["pc"] == "clothing|accessories"]
    assert len(worn) == 2 and len(searches) == 4
    # Adult also covers patterns with no age tag, so it isn't limited by age.
    assert {s.get("fit") for s in worn} == {fit}


def test_a_yarns_own_patterns_are_searched_for_too():
    client, fake = make()
    client.patterns(weight="worsted", crafts=["knitting"], yards=600, yarn="cascade-220")
    searches = [dict(r.url.params) for r in fake.requests if r.url.path == "/patterns/search.json"]
    own = [s for s in searches if "yarn" in s]
    assert len(searches) == 3 and len(own) == 1
    assert own[0]["yarn"] == "cascade-220" and own[0]["yardage"] == "1|600"
    assert own[0]["availability"] == "-discontinued"


def printing(not_available=False, out_of_print=False):
    return {"pattern_not_available": not_available, "pattern_source": {"out_of_print": out_of_print}}


@pytest.mark.parametrize(
    ("extra", "available", "print_only"),
    [
        ({}, True, False),  # nothing says otherwise
        ({"downloadable": True, "printings": [printing()]}, True, False),
        ({"downloadable": False, "printings": [printing()]}, True, True),
        ({"downloadable": True, "printings": [printing(out_of_print=True), printing()]}, True, False),
        ({"downloadable": True, "printings": [printing(out_of_print=True)]}, False, False),
        ({"downloadable": False, "printings": [printing(not_available=True)]}, False, False),
    ],
)
def test_availability_comes_from_the_printings(extra, available, print_only):
    p = parse_pattern(pattern(1, "Hat", 200, **extra))
    assert (p.available, p.print_only) == (available, print_only)


def test_patterns_keep_their_categories_and_ages():
    (cardigan,) = [p for p in make()[0].patterns(weight="worsted", crafts=["knitting"], yards=600, include={"baby"}) if p.name == "Baby Cardigan"]
    assert cardigan.categories == ("clothing/sweater/cardigan",)
    assert cardigan.ages == {"baby"}
    assert cardigan.worn and cardigan.sized


def test_replies_are_cached_until_they_expire():
    now = [0.0]
    client, fake = make(clock=lambda: now[0])
    client.yarns([1])
    client.yarns([1])
    assert len(fake.requests) == 1
    now[0] = 16 * 60
    client.yarns([1])
    assert len(fake.requests) == 2


def test_full_cache_is_cleared(monkeypatch):
    monkeypatch.setattr("app.ravelry.CACHE_ENTRIES", 1)
    client, fake = make()
    for i in (1, 2, 1):
        client.yarns([i])
    assert len(fake.requests) == 3


@pytest.mark.parametrize(
    ("status", "message", "ours"),
    [(401, "rejected", 502), (403, "rejected", 502), (429, "limiting", 503), (500, "500", 502)],
)
def test_error_statuses_are_explained(status, message, ours):
    client, _ = make(FakeRavelry(status=status))
    with pytest.raises(RavelryError, match=message) as error:
        client.yarns([1])
    assert error.value.status == ours


@pytest.mark.parametrize("body", [b"<html>", b"[]", b"{}"])
def test_unreadable_replies_are_explained(body):
    client, _ = make(FakeRavelry(body=body))
    with pytest.raises(RavelryError, match="can't read"):
        client.yarns([1])
    with pytest.raises(RavelryError, match="can't read"):
        client.search_yarns("sample")


def test_a_dropped_connection_is_retried_once():
    fake = FakeRavelry()
    calls = []

    def flaky(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("dropped")
        return fake.reply(request)

    client, _ = make(httpx.MockTransport(flaky))
    assert 1 in client.yarns([1])
    assert len(calls) == 2


def test_connection_failure_is_explained():
    def fail(request):
        raise httpx.ConnectError("no network")

    client, _ = make(httpx.MockTransport(fail))
    with pytest.raises(RavelryError, match="Couldn't reach"):
        client.yarns([1])


def test_missing_credentials_make_no_request():
    fake = FakeRavelry()
    with pytest.raises(RavelryError, match=r"\.env"):
        RavelryClient(Settings(), transport=fake).yarns([1])
    assert fake.requests == []


def test_missing_yarn_is_404():
    client, _ = make()
    with pytest.raises(RavelryError) as error:
        client.yarn(999)
    assert error.value.status == 404


def test_sparse_records_parse():
    y = parse_yarn({"id": 1, "yarn_company": {"name": "Sample Mills"}, "yarn_fibers": [None]})
    assert (y.brand, y.weight, y.yards, y.fibers) == ("Sample Mills", None, None, frozenset())
    p = parse_pattern({"id": 2, "packs": [{"yarn": {"id": 5}}, {}], "rating_average": "n/a"})
    assert (p.yards_min, p.rating, p.yarn_ids, p.url) == (None, 0.0, (5,), "")
    assert (p.projects, p.favorites, p.queued) == (0, 0, 0)


def test_pattern_yardage_and_weight_names_are_normalised():
    p = parse_pattern(pattern(1, "Wrap", None, 500, weight="Light Fingering"))
    assert (p.yards_min, p.yards_max, p.weight) == (500, 500, "light-fingering")


def test_only_https_photos_are_used():
    assert parse_yarn({"id": 1, "first_photo": {"medium_url": "javascript:alert(1)"}}).photo is None


def test_settings_come_from_env_file_and_hide_the_password(tmp_path, monkeypatch):
    # setenv first so monkeypatch restores whatever load_dotenv writes.
    for name in ("RAVELRY_USERNAME", "RAVELRY_PASSWORD"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    env = tmp_path / ".env"
    env.write_text("RAVELRY_USERNAME=sample-user\nRAVELRY_PASSWORD=sample-pass\n")
    settings = load_settings(env)
    assert settings.ravelry_username == "sample-user"
    assert settings.ravelry_password == "sample-pass"
    assert "sample-pass" not in repr(settings)
