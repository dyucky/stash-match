"""A stand-in for Ravelry, answering with invented yarns and patterns."""

from __future__ import annotations

import httpx

WOOL, MERINO, ACRYLIC = "Wool", "Merino", "Acrylic"


def yarn(id, name, brand, weight="Worsted", yardage=220, grams=100, fibers=((WOOL, 100),)):
    return {
        "id": id,
        "name": name,
        "yarn_company_name": brand,
        "yarn_weight": {"name": weight} if weight else None,
        "yardage": yardage,
        "grams": grams,
        "yarn_fibers": [{"fiber_type": {"name": f}, "percentage": pct} for f, pct in fibers],
        "photos": [{"medium_url": f"https://images.example/yarn{id}.jpg"}],
    }


def pattern(id, name, low, high=None, craft="Knitting", weight="Worsted", yarns=(1,), **extra):
    return {
        "id": id,
        "name": name,
        "permalink": name.lower().replace(" ", "-"),
        "pattern_author": {"name": "Sample Designer"},
        "craft": {"name": craft},
        "yarn_weight": {"name": weight} if weight else None,
        "yardage": low,
        "yardage_max": high,
        "rating_average": 4.5,
        "rating_count": 100,
        "projects_count": 1200,
        "favorites_count": 3400,
        "queued_projects_count": 56,
        "comments_count": 7,
        "created_at": "2020/01/01 09:00:00 -0400",
        "free": False,
        "photos": [],
        "packs": [{"yarn_id": y} for y in yarns],
        **extra,
    }


CARDIGAN = {
    "permalink": "cardigan",
    "parent": {
        "permalink": "sweater",
        "parent": {"permalink": "clothing", "parent": {"permalink": "categories"}},
    },
}

BABY = [{"permalink": "baby"}, {"permalink": "seamless"}]

YARNS = [
    yarn(1, "Hillside Worsted", "Sample Mills"),
    yarn(2, "Meadow Merino", "Sample Mills", weight="DK", fibers=((MERINO, 100),)),
    yarn(3, "Everyday", "Other Yarns", fibers=((ACRYLIC, 70), (WOOL, 30))),
    yarn(4, "Mystery", "Sample Mills", weight=None, yardage=None, grams=None, fibers=()),
]

PATTERNS = [
    pattern(10, "Big Cardigan", 600, 640, pattern_categories=[CARDIGAN]),
    pattern(19, "Baby Cardigan", 300, pattern_categories=[CARDIGAN], pattern_attributes=BABY),
    pattern(11, "Small Hat", 150, free=True),
    pattern(12, "Graded Pullover", 500, 1400, pattern_categories=[CARDIGAN]),
    pattern(13, "Huge Blanket", 2000),
    pattern(14, "Crochet Shawl", 580, craft="Crochet", yarns=(3,), free=True),
    pattern(15, "No Yardage Scarf", None),
    pattern(16, "Fine Socks", 400, weight="Fingering"),
    pattern(17, "Loom Wrap", 400, craft="Weaving"),
    pattern(18, "Unknown Yarn Cowl", 300, yarns=()),
]


class FakeRavelry(httpx.MockTransport):
    """Ignores the craft and weight filters, so the app's own rechecks get tested."""

    def __init__(self, yarns=YARNS, patterns=PATTERNS, status=200, body=None):
        super().__init__(self.reply)
        self.records = {"yarns": yarns, "patterns": patterns}
        self.status = status
        self.body = body
        self.requests: list[httpx.Request] = []

    def reply(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={})
        if self.body is not None:
            return httpx.Response(200, content=self.body)

        kind = request.url.path.strip("/").split("/")[0].removesuffix(".json")
        records = self.records[kind]
        if request.url.path.endswith("/search.json"):
            brief = [{k: v for k, v in r.items() if k != "yarn_fibers"} for r in records]
            first_page = request.url.params.get("page", "1") == "1"
            return httpx.Response(200, json={kind: brief if first_page else []})
        ids = request.url.query.decode().removeprefix("ids=").split("+")
        found = {str(r["id"]): r for r in records if str(r["id"]) in ids}
        return httpx.Response(200, json={kind: found})
