import os
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import text

from app.db import Settings
from app.provider import Provider, Rejected, Unavailable

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
router = APIRouter(prefix="/api")


class Failure(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    city: City
    diet: Diet
    allergens: list[Allergen] = Field(max_length=20)
    budget: int | None = Field(default=None, gt=0, le=2147483647)

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(cls, value):
        if not isinstance(value, str):
            raise ValueError("invalid city")
        name = value.strip().title()
        return {"Bangalore": "Bengaluru", "Bombay": "Mumbai", "New Delhi": "Delhi",
                "Madras": "Chennai", "Poona": "Pune"}.get(name, name)

    @field_validator("allergens", mode="before")
    @classmethod
    def normalize_allergens(cls, values):
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError("invalid allergens")
        aliases = {"peanuts": "peanut", "tree_nuts": "tree_nut", "eggs": "egg"}
        names = [v.strip().lower().replace(" ", "_") for v in values]
        return sorted({aliases.get(name, name) for name in names})

    @field_validator("budget")
    @classmethod
    def validate_budget(cls, value):
        if value is None:
            raise ValueError("omit budget for unlimited")
        return value


def digest(token):
    return sha256(token.encode()).hexdigest()


def resolve(conn, token, scope):
    if not token or len(token) > 128:
        return None
    return conn.scalar(text("""
        SELECT owner FROM genie.sessions WHERE digest=:digest AND scope=:scope
          AND expires_at > clock_timestamp()
    """), {"digest": digest(token), "scope": scope})


def profile_for(conn, owner):
    row = conn.execute(text("""
        SELECT city, diet, allergens, budget, address, lat, lng, version
        FROM genie.profiles WHERE owner=:owner
    """), {"owner": owner}).mappings().one_or_none()
    return dict(row) if row else None


def issue(conn, owner, scope, parent=None):
    token = token_urlsafe(32)
    conn.execute(text("""
        INSERT INTO genie.sessions (digest, owner, scope, expires_at, parent)
        VALUES (:digest, :owner, :scope, clock_timestamp() + interval '1 hour', :parent)
    """), {"digest": digest(token), "owner": owner, "scope": scope, "parent": parent})
    return token


def limit(conn, request):
    key = digest(request.client.host if request.client else "unknown")
    hits = conn.scalar(text("""
        INSERT INTO genie.throttle (source, bucket, hits)
        VALUES (:key, date_trunc('minute', clock_timestamp()), 1)
        ON CONFLICT (source) DO UPDATE SET bucket=excluded.bucket,
            hits=CASE WHEN throttle.bucket=excluded.bucket THEN throttle.hits+1 ELSE 1 END
        RETURNING hits
    """), {"key": key})
    if hits > 120:
        raise Failure(429, "RATE_LIMIT", "Try again next minute.")


def save_profile(conn, owner, profile, version=None):
    fields = profile.model_dump() | {"owner": owner, "version": version}
    if version is None:
        conn.execute(text("""
            INSERT INTO genie.profiles (owner, city, diet, allergens, budget, address, lat, lng)
            SELECT :owner, :city, :diet, :allergens, :budget, :city || ' demo location',
                   avg(lat), avg(lng) FROM genie.restaurants WHERE city=:city
        """), fields)
    elif version == 0:
        result = conn.execute(text("""
            INSERT INTO genie.profiles (owner, city, diet, allergens, budget, address, lat, lng)
            VALUES (:owner, :city, :diet, :allergens, :budget, :address, :lat, :lng)
            ON CONFLICT (owner) DO NOTHING
        """), fields)
        if not result.rowcount:
            raise Failure(409, "STALE_PROFILE", "Reload the profile and try again.")
    else:
        result = conn.execute(text("""
            UPDATE genie.profiles SET city=:city, diet=:diet, allergens=:allergens,
                budget=:budget, address=:address, lat=:lat, lng=:lng, version=version+1
            WHERE owner=:owner AND version=:version
        """), fields)
        if not result.rowcount:
            raise Failure(409, "STALE_PROFILE", "Reload the profile and try again.")


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: SecretStr = Field(min_length=8, max_length=256)


class Address(Profile):
    address: str = Field(min_length=1, max_length=240)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    version: int = Field(ge=0, le=2147483647)


def same_origin(request: Request):
    origin = os.getenv("APP_ORIGIN") or str(request.base_url).rstrip("/")
    if request.headers.get("origin") != origin or request.headers.get("sec-fetch-site") == "cross-site":
        raise Failure(403, "ORIGIN_DENIED", "Use the application origin.")


def web_owner(conn, request):
    owner = resolve(conn, request.cookies.get("session"), "web")
    if not owner:
        raise Failure(401, "LOGIN_REQUIRED", "Sign in again.")
    return owner


@router.post("/auth/signup", dependencies=[Depends(same_origin)])
@router.post("/auth/login", dependencies=[Depends(same_origin)])
def authenticate(data: Credentials, request: Request, response: Response):
    with request.app.state.db.begin() as conn:
        limit(conn, request)
    try:
        provider = getattr(request.app.state, "provider", None)
        if provider is None:
            settings = Settings()
            provider = Provider(settings.supabase_url, settings.supabase_publishable_key)
        action = request.url.path.rsplit("/", 1)[1]
        principal = getattr(provider, action)(data.email, data.password.get_secret_value())
    except Rejected:
        raise Failure(401, "AUTH_FAILED", "Check your sign-in details.") from None
    except Unavailable:
        raise Failure(503, "AUTH_UNAVAILABLE", "Authentication unavailable.") from None
    if principal is None:
        response.status_code = 202
        return {"confirmation_pending": True}
    with request.app.state.db.begin() as conn:
        owner = conn.scalar(text("""
            INSERT INTO genie.users (provider_id) VALUES (:principal)
            ON CONFLICT (provider_id) DO UPDATE SET provider_id=excluded.provider_id RETURNING id
        """), {"principal": principal})
        return start_session(conn, request, response, owner)


def start_session(conn, request, response, owner):
    revoke(conn, request)
    token = issue(conn, owner, "web")
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie("session", token, secure=True, httponly=True, samesite="strict", max_age=3600)
    return {"profile": profile_for(conn, owner)}


@router.post("/auth/demo", dependencies=[Depends(same_origin)])
def demo(request: Request, response: Response):
    """Create a separate simulated customer. Never look up an existing account."""
    with request.app.state.db.begin() as conn:
        limit(conn, request)
        owner = conn.scalar(text("INSERT INTO genie.users DEFAULT VALUES RETURNING id"))
        save_profile(conn, owner, Profile(city="Bengaluru", diet="nonveg", allergens=[]))
        return start_session(conn, request, response, owner)


def revoke(conn, request):
    conn.execute(text("DELETE FROM genie.sessions WHERE digest=:key AND scope='web'"),
                 {"key": digest(request.cookies.get("session", ""))})


@router.post("/auth/logout", dependencies=[Depends(same_origin)])
def logout(request: Request, response: Response):
    with request.app.state.db.begin() as conn:
        revoke(conn, request)
    response.delete_cookie("session", secure=True, httponly=True, samesite="strict")
    return {"signed_out": True}


@router.get("/profile")
def read_profile(request: Request):
    with request.app.state.db.connect() as conn:
        saved = profile_for(conn, web_owner(conn, request))
        if not saved:
            raise Failure(404, "PROFILE_REQUIRED", "Save a delivery profile first.")
        return saved


@router.patch("/profile", dependencies=[Depends(same_origin)])
def update_profile(profile: Address, request: Request):
    with request.app.state.db.begin() as conn:
        owner = web_owner(conn, request)
        save_profile(conn, owner, profile, profile.version)
        return profile_for(conn, owner)


@router.post("/eval/token")
def evaluate(profile: Profile, request: Request, response: Response):
    with request.app.state.db.begin() as conn:
        limit(conn, request)
        owner = conn.scalar(text("INSERT INTO genie.users DEFAULT VALUES RETURNING id"))
        save_profile(conn, owner, profile)
        response.headers["Cache-Control"] = "no-store"
        return {"token": issue(conn, owner, "eval")}
