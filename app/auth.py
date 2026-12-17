"""Opaque sessions. Only digests are persisted. Privileges come from the database."""

import secrets
from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    SecretStr,
    StringConstraints,
    field_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import hosted
from app.audit import digest, record, reject
from app.db import Login, User, now, uid

router = APIRouter(prefix="/auth", tags=["Sessions"])
credentials_router = APIRouter(prefix="/auth", tags=["Sessions"])
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
COOKIE = "meridian_session"


def session(request: Request) -> Iterator[Session]:
    state = request.app.state
    with (
        state.visitors.scoped(request) if state.settings.hosted else state.sessions()
    ) as db:
        db.info.update(request_id=uid("req"), settings=request.app.state.settings)
        yield db


DB = Annotated[Session, Depends(session)]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, pattern=r"^[a-zA-Z0-9._-]{3,48}$"
        ),
    ]
    password: SecretStr

    @field_validator("password")
    @classmethod
    def valid(cls, value):
        raw = value.get_secret_value()
        if not 12 <= len(raw) <= 128 or not raw.strip():
            raise ValueError("Invalid password length")
        raw.encode("utf-8")
        return value


def identity(user: User):
    return {"id": user.id, "username": user.username, "role": user.role}


def require_write_header(request: Request, db: Session, actor: str | None = None):
    # A cross-origin form cannot set this header. No cross-origin requests are allowed.
    if request.headers.get("X-Requested-With") != "Meridian":
        reject(db, 403, "Request denied", "request_denied", actor)


def current(request: Request, db: DB) -> User:
    cfg = db.info["settings"]
    key = request.cookies.get(hosted.COOKIE if cfg.hosted else COOKIE, "")
    if not key and request.url.path == "/auth/me":
        # Opening the sign-in page is a routine session probe.
        raise HTTPException(401, "Authentication required")
    login = db.get(Login, digest(key)) if key else None
    user = db.get(User, login.user_id) if login and login.expires_at > now() else None
    if (
        not user
        or (user.demo and not (cfg.demo or cfg.hosted))
        or (cfg.hosted and (not user.demo or user.role != "analyst"))
    ):
        reject(db, 401, "Authentication required", "session_denied", None)
    if request.method not in ("GET", "HEAD"):
        require_write_header(request, db, user.id)
    request.state.actor = user.id
    return user


Actor = Annotated[User, Depends(current)]


def analyst(user: Actor, db: DB) -> User:
    if user.role not in ("analyst", "admin"):
        reject(db, 403, "Access denied", "privilege_denied", user.id)
    return user


Reviewer = Annotated[User, Depends(analyst)]


def issue(user: User, db: Session, response: Response, request: Request, *, token=None):
    config = db.info["settings"]
    name = hosted.COOKIE if config.hosted else COOKIE
    old = request.cookies.get(name)
    if old and (previous := db.get(Login, digest(old))):
        db.delete(previous)
    token = token or secrets.token_urlsafe(32)
    db.add(
        Login(
            digest=digest(token),
            user_id=user.id,
            expires_at=now() + timedelta(minutes=config.session_minutes),
        )
    )
    record(db, "login", user.id)
    db.commit()
    response.set_cookie(
        name,
        token,
        max_age=config.session_minutes * 60,
        httponly=True,
        secure=config.secure_cookie,
        samesite="strict",
    )
    return identity(user)


@credentials_router.post("/register", status_code=201)
def register(body: Credentials, db: DB, response: Response, request: Request):
    require_write_header(request, db)
    user = User(
        username=body.username,
        password_hash=hasher.hash(body.password.get_secret_value()),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        reject(db, 409, "Registration unavailable", "registration_failed", None)
    record(db, "registration", user.id)
    return issue(user, db, response, request)


@credentials_router.post("/login")
def login(body: Credentials, db: DB, response: Response, request: Request):
    require_write_header(request, db)
    user = db.scalar(select(User).where(User.username == body.username))
    try:
        hasher.verify(
            user.password_hash if user else dummy_hash, body.password.get_secret_value()
        )
    except VerificationError:
        pass
    else:
        if user and (not user.demo or db.info["settings"].demo):
            return issue(user, db, response, request)
    reject(
        db,
        401,
        "Invalid credentials",
        "login_failed",
        None,
        subject=digest(body.username),
    )


@router.get("/me")
def me(user: Actor):
    return identity(user)


@router.post("/logout", status_code=204)
def logout(user: Actor, db: DB, request: Request, response: Response):
    cfg = db.info["settings"]
    name = hosted.COOKIE if cfg.hosted else COOKIE
    db.delete(db.get(Login, digest(request.cookies[name])))
    record(db, "logout", user.id)
    db.commit()
    if cfg.hosted:
        request.app.state.visitors.logout(request)
    response.delete_cookie(
        name,
        httponly=True,
        samesite="strict",
        secure=db.info["settings"].secure_cookie,
    )


@credentials_router.post("/demo")
def demo_login(db: DB, request: Request, response: Response):
    from app.seed import DEMO_ID

    if not db.info["settings"].demo:
        reject(db, 404, "Not found", "demo_denied", None)
    require_write_header(request, db)
    user = db.get(User, DEMO_ID)
    if not user or not user.demo or user.role != "analyst":
        reject(db, 404, "Development account unavailable", "demo_denied", None)
    return issue(user, db, response, request)
