"""The only module that talks to Ravelry.

Every Ravelry path, parameter and field name lives here. The official docs need a
login, so names came from public third-party clients and were confirmed against the
live API. Run `python -m scripts.check_api` to confirm them again.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from .config import Settings
from .matching import FIBERS, WEIGHTS, Pattern, Yarn

BASE_URL = "https://api.ravelry.com"
PATTERN_URL = "https://www.ravelry.com/patterns/library/"

YARN_RESULTS = 50
PATTERN_PAGE_SIZE = 100
IDS_PER_REQUEST = 50
PARALLEL_REQUESTS = 3
CACHE_SECONDS = 15 * 60
CACHE_ENTRIES = 500
ATTEMPTS = 2  # connections to Ravelry occasionally drop

log = logging.getLogger("uvicorn.error")


class RavelryError(Exception):
    """A problem reaching Ravelry. The message is shown to the user."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


class RavelryClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._configured = bool(settings.ravelry_username and settings.ravelry_password)
        self._http = httpx.Client(
            auth=(settings.ravelry_username, settings.ravelry_password),
            timeout=20,
            transport=transport,
        )
        self._clock = clock
        self._cache: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    # --- public methods -------------------------------------------------------

    def search_yarns(self, query: str) -> list[Yarn]:
        found = self._list(
            self.get("/yarns/search.json", {"query": query, "page_size": YARN_RESULTS}), "yarns"
        )
        # Search results are brief; the full records add fiber content.
        details = self.yarns(y["id"] for y in found)
        yarns = [details.get(y["id"]) or parse_yarn(y) for y in found]
        # The search also matches yarn names, so list brand matches first.
        return sorted(yarns, key=lambda y: query.lower() not in y.brand.lower())

    def yarn(self, yarn_id: int) -> Yarn:
        yarn = self.yarns([yarn_id]).get(yarn_id)
        if yarn is None:
            raise RavelryError("Ravelry doesn't have that yarn any more. Pick another one.", 404)
        return yarn

    def yarns(self, ids: Iterable[int]) -> dict[int, Yarn]:
        return {y["id"]: parse_yarn(y) for y in self._details("yarns", ids)}

    def patterns(
        self,
        *,
        weight: str,
        crafts: Iterable[str],
        yards: float,
        fibers: Iterable[str] = (),
        free_only: bool = False,
    ) -> list[Pattern]:
        """Popular patterns likely to fit. Callers must recheck every requirement."""
        most = max(1, math.ceil(yards))
        # Popular small patterns would fill a single search, so also ask for ones
        # that use at least half the yarn.
        ranges = (f"{max(1, most // 2)}|{most}", f"1|{most}")
        searches = []
        for craft in crafts:  # separately, so one craft can't crowd out the other
            for yardage in ranges:
                params = {
                    "craft": craft,
                    "weight": weight,
                    "yardage": yardage,
                    "page_size": PATTERN_PAGE_SIZE,
                }
                if fibers:
                    params["fibertype"] = "|".join(sorted(set().union(*(FIBERS[f] for f in fibers))))
                if free_only:
                    params["availability"] = "free"
                searches.append(params)
        pages = self._parallel(lambda p: self.get("/patterns/search.json", p), searches)
        ids = [p["id"] for page in pages for p in self._list(page, "patterns")]
        return [parse_pattern(p) for p in self._details("patterns", ids)]

    # --- requests -------------------------------------------------------------

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        if not self._configured:
            raise RavelryError(
                "Ravelry credentials are missing. Copy .env.example to .env, add your "
                "username and password, then restart the site.",
                503,
            )
        url = httpx.URL(BASE_URL + path)
        if params:
            url = url.copy_merge_params(params)
        key = str(url)
        with self._lock:
            cached = self._cache.get(key)
        if cached and cached[0] > self._clock():
            return cached[1]

        response = self._send(url)
        if response.status_code in (401, 403):
            raise RavelryError("Ravelry rejected the credentials. Check the values in .env.")
        if response.status_code == 429:
            raise RavelryError("Ravelry is limiting requests. Wait a minute and try again.", 503)
        if response.status_code != 200:
            raise RavelryError(f"Ravelry returned an error (status {response.status_code}).")
        try:
            data = response.json()
        except ValueError as exc:
            raise RavelryError("Ravelry sent a reply this site can't read.") from exc
        if not isinstance(data, dict):
            raise RavelryError("Ravelry sent a reply this site can't read.")

        with self._lock:
            if len(self._cache) >= CACHE_ENTRIES:
                self._cache.clear()
            self._cache[key] = (self._clock() + CACHE_SECONDS, data)
        return data

    def _send(self, url: httpx.URL) -> httpx.Response:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._http.get(url)
            except httpx.TransportError as exc:
                log.warning("Ravelry request failed, attempt %s: %r", attempt, exc)
                cause = exc
        raise RavelryError("Couldn't reach Ravelry. Try again in a moment.") from cause

    def _details(self, kind: str, ids: Iterable[int]) -> list[dict]:
        """Full records for many ids, in order and without repeats."""
        unique = list(dict.fromkeys(int(i) for i in ids))
        batches = [
            unique[i : i + IDS_PER_REQUEST] for i in range(0, len(unique), IDS_PER_REQUEST)
        ]
        # Ravelry needs a literal "+" between ids. Passing them as params would
        # encode it as %2B, so the query string is part of the path.
        paths = [f"/{kind}.json?ids=" + "+".join(map(str, batch)) for batch in batches]
        records: dict[int, dict] = {}
        for page in self._parallel(self.get, paths):
            found = page.get(kind)
            if not isinstance(found, dict):
                raise RavelryError("Ravelry sent a reply this site can't read.")
            records.update({r["id"]: r for r in found.values() if r})
        return [records[i] for i in unique if i in records]

    @staticmethod
    def _list(page: dict, kind: str) -> list[dict]:
        found = page.get(kind)
        if not isinstance(found, list):
            raise RavelryError("Ravelry sent a reply this site can't read.")
        return found

    @staticmethod
    def _parallel(call: Callable[[Any], dict], items: list) -> list[dict]:
        with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
            return list(pool.map(call, items))


# --- turning Ravelry records into ours ----------------------------------------


def parse_yarn(raw: dict) -> Yarn:
    company = raw.get("yarn_company") or {}
    fibers = (
        ((f or {}).get("fiber_type") or {}).get("name") for f in raw.get("yarn_fibers") or []
    )
    return Yarn(
        id=raw["id"],
        name=raw.get("name") or "Unnamed yarn",
        brand=raw.get("yarn_company_name") or company.get("name") or "",
        weight=_weight_key(raw.get("yarn_weight")),
        yards=_positive(raw.get("yardage")),
        grams=_positive(raw.get("grams")),
        fibers=frozenset(f.strip().lower() for f in fibers if f),
        photo=_photo(raw),
    )


def parse_pattern(raw: dict) -> Pattern:
    yardages = sorted(
        y for y in (_positive(raw.get("yardage")), _positive(raw.get("yardage_max"))) if y
    )
    permalink = raw.get("permalink")
    yarn_ids = (
        pack.get("yarn_id") or (pack.get("yarn") or {}).get("id")
        for pack in raw.get("packs") or []
    )
    return Pattern(
        id=raw["id"],
        name=raw.get("name") or "Untitled pattern",
        designer=(raw.get("pattern_author") or {}).get("name") or "",
        craft=((raw.get("craft") or {}).get("name") or "").lower(),
        weight=_weight_key(raw.get("yarn_weight")),
        yards_min=yardages[0] if yardages else None,
        yards_max=yardages[-1] if yardages else None,
        rating=_positive(raw.get("rating_average")) or 0.0,
        rating_count=int(_positive(raw.get("rating_count")) or 0),
        projects=int(_positive(raw.get("projects_count")) or 0),
        favorites=int(_positive(raw.get("favorites_count")) or 0),
        queued=int(_positive(raw.get("queued_projects_count")) or 0),
        free=bool(raw.get("free")),
        photo=_photo(raw),
        url=PATTERN_URL + permalink if permalink else "",
        yarn_ids=tuple(dict.fromkeys(i for i in yarn_ids if i)),
    )


def _weight_key(raw: dict | None) -> str | None:
    """'Light Fingering' -> 'light-fingering', or None if it isn't a weight we know."""
    key = re.sub(r"[^a-z]+", "-", ((raw or {}).get("name") or "").lower()).strip("-")
    return key if key in WEIGHTS else None


def _positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _photo(raw: dict) -> str | None:
    photo = raw.get("first_photo") or next(iter(raw.get("photos") or []), None) or {}
    url = photo.get("medium_url") or photo.get("square_url") or photo.get("small_url") or ""
    return url if url.startswith("https://") else None
