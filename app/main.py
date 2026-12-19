"""The website: its pages, and the JSON API behind them."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from .auth import (
    COOKIE,
    MIN_PASSWORD,
    SESSION_SECONDS,
    AccountError,
    Accounts,
    AccountTaken,
    TooManyAttempts,
    check_email,
)
from .config import ROOT, load_settings
from .db import Database, now_text
from .fibers import SavedFibers
from .history import History
from .mail import Mailer
from .marks import Mark, Marks
from .matching import (
    AGE_GROUPS,
    FIBERS,
    WEIGHTS,
    InputError,
    Match,
    Skipped,
    Unit,
    Yarn,
    check_fibers,
    fiber_fit,
    filter_fibers,
    find_candidates,
    rank,
    total_yards,
)
from .ravelry import RavelryClient, RavelryError

app = FastAPI(title="Stash Match")
log = logging.getLogger("uvicorn.error")


class State:
    """The database and what's built on it, opened when first needed."""

    def __init__(self, path: Path) -> None:
        db = Database(path)
        self.accounts = Accounts(db)
        self.history = History(db)
        self.fibers = SavedFibers(db)
        self.marks = Marks(db)


@lru_cache
def get_state() -> State:
    return State(load_settings().database)


# Everything else, including the API docs, needs a login.
OPEN_PATHS = {
    "/login.html",
    "/signup.html",
    "/login.js",
    "/style.css",
    "/api/login",
    "/api/signup",
}


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if path in OPEN_PATHS:
        return await call_next(request)
    accounts = get_state().accounts
    user_id = await run_in_threadpool(accounts.user_for, request.cookies.get(COOKIE))
    if user_id is not None:
        request.state.user_id = user_id
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "Sign in to continue."}, 401)
    # Relative, because the site may be served under a path such as /stash-match/.
    return RedirectResponse("../" * (path.count("/") - 1) + "login.html", 303)


@lru_cache
def get_client() -> RavelryClient:
    return RavelryClient(load_settings())


def current_user(request: Request) -> int:
    return request.state.user_id  # set by require_login


Client = Annotated[RavelryClient, Depends(get_client)]
UserId = Annotated[int, Depends(current_user)]
WeightChoice = Literal[tuple(WEIGHTS)]  # type: ignore[valid-type]
# Any fiber name: the list's own, or one typed in. check_fibers checks them.
FiberChoice = Annotated[str, Query(max_length=60)]
Percent = Annotated[float, Query(ge=0, le=100, allow_inf_nan=False)]
AgeGroup = Literal[tuple(AGE_GROUPS)]  # type: ignore[valid-type]


@app.exception_handler(RavelryError)
def ravelry_error(request: Request, exc: RavelryError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, exc.status)


@app.exception_handler(InputError)
def input_error(request: Request, exc: InputError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 400)


@app.exception_handler(AccountError)
def account_error(request: Request, exc: AccountError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409 if isinstance(exc, AccountTaken) else 400)


@app.exception_handler(sqlite3.Error)
def database_error(request: Request, exc: sqlite3.Error) -> JSONResponse:
    log.error("Database error: %s", exc)
    return JSONResponse({"detail": "Couldn't read or save your data. Try again."}, 500)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    field = exc.errors()[0]["loc"][-1]
    messages = {
        "amount": "Enter an amount greater than zero.",
        "yards_per_skein": "Enter yards per skein as a number greater than zero.",
        "username": "Enter a username of up to 50 characters.",
        "email": "Enter a valid email address, like name@example.com.",
        "password": f"Use a password of at least {MIN_PASSWORD} characters.",
        "q": "Type at least two letters of the brand.",
    }
    if field == "password" and request.url.path == "/api/users":
        messages["password"] = "Enter a password."
    return JSONResponse({"detail": messages.get(field, f"Check the value for {field}.")}, 400)


class Login(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class NewAccount(BaseModel):
    username: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
    ]
    password: str = Field(min_length=MIN_PASSWORD, max_length=1000)


class NewUser(NewAccount):
    email: str = Field(min_length=3, max_length=254)
    # Only the owner makes these, so the password can be any length they choose.
    password: str = Field(min_length=1, max_length=1000)


def get_mailer() -> Mailer:
    return Mailer(load_settings())


def owner(user_id: UserId) -> int:
    if not get_state().accounts.is_owner(user_id):
        raise HTTPException(403, "Only the site's owner can manage accounts.")
    return user_id


@app.get("/api/me")
def me(user_id: UserId) -> dict:
    accounts = get_state().accounts
    return {"username": accounts.username(user_id), "owner": accounts.is_owner(user_id)}


@app.get("/api/users")
def users(_: Annotated[int, Depends(owner)]) -> dict:
    return {"users": get_state().accounts.list()}


@app.post("/api/users", status_code=201)
def create_user(
    details: NewUser,
    owner_id: Annotated[int, Depends(owner)],
    mailer: Annotated[Mailer, Depends(get_mailer)],
) -> dict:
    """Add someone's account, then email the owner about it."""
    accounts = get_state().accounts
    email = check_email(details.email)
    accounts.create(details.username, details.password, email)
    log.info("Account %r created by %r", details.username, accounts.username(owner_id))
    alert = mailer.send(
        f"New Stash Match account: {details.username}",
        f"An account was created on Stash Match.\n\n"
        f"Username: {details.username}\n"
        f"Email: {email}\n"
        f"Created by: {accounts.username(owner_id)}\n"
        f"Time: {now_text()} (UTC)\n",
    )
    return {"username": details.username, "email": email, "alert": alert}


@app.get("/api/signup")
def signup_open() -> dict:
    return {"open": not get_state().accounts.exist()}


@app.post("/api/signup", status_code=204)
def signup(details: NewAccount, request: Request, response: Response) -> None:
    """Create the first account. Closed after that: every account uses the same Ravelry keys."""
    accounts = get_state().accounts
    if accounts.exist() or not accounts.create_first(details.username, details.password):
        raise HTTPException(403, "This site already has an account. Sign in instead.")
    login(Login(username=details.username, password=details.password), request, response)


@app.post("/api/login", status_code=204)
def login(details: Login, request: Request, response: Response) -> None:
    accounts = get_state().accounts
    if not accounts.exist():
        raise HTTPException(503, "No account exists yet. Create one first.")
    try:
        token = accounts.sign_in(details.username, details.password)
    except TooManyAttempts:
        raise HTTPException(429, "Too many wrong attempts. Try again in 5 minutes.") from None
    if token is None:
        raise HTTPException(401, "That username or password isn't right.")
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax", secure=https
    )


@app.post("/api/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    get_state().accounts.sign_out(request.cookies[COOKIE])
    response.delete_cookie(COOKIE)


@app.get("/api/options")
def options() -> dict:
    """Choices for the form, so the page doesn't keep its own copy."""
    return {
        "weights": [
            {"value": key, "name": w.name, "hint": w.hint}
            for key, w in WEIGHTS.items()
            if key not in ("thread", "cobweb")
        ],
        "fibers": list(FIBERS),
        "saved_fibers": [f for f in get_state().fibers.list() if f not in FIBERS],
    }


@app.get("/api/yarns")
def yarns(
    client: Client,
    q: Annotated[str, Query(min_length=2, max_length=100)],
    fiber: Annotated[list[FiberChoice], Query()] = [],
    fiber_min: Annotated[list[Percent], Query()] = [],
) -> dict:
    wants = check_fibers(fiber, fiber_min)
    found = client.search_yarns(q.strip())
    if wants:
        found = [y for y in found if fiber_fit(y, wants)]
    return {"yarns": [_yarn_json(y) for y in found]}


@app.get("/api/patterns")
def patterns(
    client: Client,
    user_id: UserId,
    amount: Annotated[float, Query(gt=0, le=1_000_000, allow_inf_nan=False)],
    unit: Unit,
    craft: Literal["knitting", "crochet", "both"] = "both",
    yarn_id: int | None = None,
    weight: WeightChoice | None = None,
    yards_per_skein: Annotated[
        float | None, Query(gt=0, le=100_000, allow_inf_nan=False)
    ] = None,
    fiber: Annotated[list[FiberChoice], Query()] = [],
    fiber_min: Annotated[list[Percent], Query()] = [],
    include: Annotated[list[AgeGroup], Query()] = [],
    free_only: bool = False,
    discontinued: bool = False,
) -> dict:
    wants = check_fibers(fiber, fiber_min)
    if (yarn_id is None) == (weight is None):
        raise InputError("Pick a yarn, or choose a yarn weight if you don't know the brand.")

    yarn = client.yarn(yarn_id) if yarn_id is not None else None
    if yarn:
        weight = yarn.weight
        if weight is None:
            raise InputError(
                "Ravelry doesn't list a weight for this yarn. "
                "Tick \"I don't know the brand\" and choose the weight yourself."
            )
    yards, estimated = total_yards(
        amount, unit, yarn=yarn, weight=weight, yards_per_skein=yards_per_skein
    )

    crafts = ["knitting", "crochet"] if craft == "both" else [craft]
    typed = [f for f, _ in wants if f not in FIBERS]
    try:
        checked = client.patterns(
            weight=weight,
            crafts=crafts,
            yards=yards,
            fibers=[f for f, _ in wants],
            free_only=free_only,
            include=include,
            discontinued=discontinued,
        )
    except RavelryError as exc:
        # Ravelry answers a fiber name it doesn't know with an error.
        if typed and exc.ravelry_status == 500:
            raise _unknown_fibers(typed) from exc
        raise
    if typed and not checked:
        raise _unknown_fibers(typed)
    for name in typed:  # it found patterns, so offer it next time
        try:
            get_state().fibers.add(name)
        except sqlite3.Error as exc:
            log.error("Couldn't save the fiber %r: %s", name, exc)
    skipped = Skipped()
    candidates = find_candidates(
        checked,
        weight=weight,
        crafts=set(crafts),
        yards=yards,
        free_only=free_only,
        skipped=skipped,
        include=include,
        discontinued=discontinued,
    )
    # Suggested yarns are only needed to compare fibers and brands.
    suggested = (
        client.yarns(i for p in candidates for i in p.yarn_ids) if yarn or fiber else {}
    )
    candidates = filter_fibers(candidates, wants, suggested, skipped)
    matches = rank(
        candidates,
        yards=yards,
        yarn=yarn,
        fiber_choices=fiber,
        suggested_yarns=suggested,
        today=date.today(),
    )
    results = {
        "yards": round(yards),
        "estimated": estimated,
        "weight": WEIGHTS[weight].name,
        "checked": len(checked),
        "skipped_unknown_yardage": skipped.unknown_yardage,
        "skipped_unknown_fiber": skipped.unknown_fiber,
        "matches": [_match_json(m) for m in matches],
    }
    search = {
        "amount": amount,
        "unit": unit,
        "yarn": f"{yarn.brand} {yarn.name}".strip() if yarn else None,
        "weight": results["weight"],
        "craft": craft,
        "fibers": [f for f, _ in wants],
        "fiber_min": [minimum for _, minimum in wants],
        "include": include,
        "free_only": free_only,
        "discontinued": discontinued,
    }
    try:
        get_state().history.save(user_id, search, results)
        saved = True
    except sqlite3.Error as exc:  # still show the results
        log.error("Couldn't save the search: %s", exc)
        saved = False
    return {**results, "saved": saved}


class MarkChange(BaseModel):
    mark: Mark | None  # None clears it


@app.get("/api/marks")
def marks(user_id: UserId) -> dict:
    """Patterns this account has liked, to list first, or removed, to hide."""
    return get_state().marks.get(user_id)


@app.put("/api/marks/{pattern_id}", status_code=204)
def set_mark(user_id: UserId, pattern_id: int, change: MarkChange) -> None:
    get_state().marks.set(user_id, pattern_id, change.mark)


@app.get("/api/history")
def past_searches(
    user_id: UserId,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before: int | None = None,
) -> dict:
    found = get_state().history.list(user_id, limit + 1, before)  # one extra shows whether there are more
    return {"searches": found[:limit], "more": len(found) > limit}


@app.get("/api/history/{search_id}")
def past_search(user_id: UserId, search_id: int) -> dict:
    found = get_state().history.get(user_id, search_id)
    if found is None:
        raise HTTPException(404, "That saved search doesn't exist.")
    return found


def _unknown_fibers(names: list[str]) -> InputError:
    quoted = " or ".join(f"“{n}”" for n in names)
    return InputError(
        f"Ravelry found no patterns with {quoted}. "
        "Try another spelling, or choose a fiber from the list."
    )


def _yarn_json(y: Yarn) -> dict:
    return {
        "id": y.id,
        "name": y.name,
        "brand": y.brand,
        "weight": WEIGHTS[y.weight].name if y.weight else None,
        "yards": y.yards,
        "grams": y.grams,
        "fibers": sorted(y.fibers),
        "photo": y.photo,
    }


def _match_json(m: Match) -> dict:
    p = m.pattern
    return {
        "id": p.id,
        "name": p.name,
        "designer": p.designer,
        "craft": p.craft,
        "yards_min": p.yards_min,
        "yards_max": p.yards_max,
        "rating": round(p.rating, 1) if p.rating_count else None,
        "rating_count": p.rating_count,
        "projects": p.projects,
        "favorites": p.favorites,
        "queued": p.queued,
        "free": p.free,
        "print_only": p.print_only,
        "available": p.available,
        "photo": p.photo,
        "url": p.url,
        "score": m.score,
        "all_sizes": m.all_sizes,
        "reason": m.reason,
    }


# Last, so it doesn't shadow the API routes.
app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="site")
