"""One process, one disposable PostgreSQL instance, one private schema per visitor."""

import asyncio
import logging
import os
import secrets
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from hashlib import blake2s
from ipaddress import ip_network
from threading import Lock
from time import monotonic

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateSchema, DropSchema

from app.audit import digest
from app.db import uid

COOKIE = "__Host-meridian_demo"
MAX_WORKSPACES = 24
MAX_PER_NETWORK = 6
RETRY = "This demo is busy. Please try again in a minute."


class Budget:
    """Sliding one-minute limit. Call under the registry lock."""

    def __init__(self, limit):
        self.limit = limit
        self.hits = deque()

    def take(self, now):
        while self.hits and self.hits[0] <= now - 60:
            self.hits.popleft()
        if len(self.hits) >= self.limit:
            return False
        self.hits.append(now)
        return True


@dataclass
class Workspace:
    schema: str
    expires: float
    network: bytes
    active: int = 0
    requests: Budget = field(default_factory=lambda: Budget(100))
    writes: Budget = field(default_factory=lambda: Budget(25))


def bind(db, schema):
    # Reapply after every commit/rollback. SET LOCAL cannot leak to a pooled connection.
    db.info["visitor_schema"] = schema

    @event.listens_for(db, "after_begin")
    def scope(session, transaction, connection):
        connection.execute(select(func.set_config("search_path", schema, True)))


class Visitors:
    """A bounded registry for one worker. Only server-generated identifiers reach DDL."""

    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings
        self.lock = Lock()
        self.building = Lock()
        self.workspaces = {}
        self.retired = set()
        self.requests = Budget(900)
        self.starts = Budget(12)
        self.salt = secrets.token_bytes(16)
        self.render = os.getenv("RENDER") == "true"

    def network_key(self, request):
        # Render appends the visitor address. Ignore user-supplied prefixes and
        # all proxy headers when running elsewhere. Only used for availability.
        address = request.client.host if request.client else ""
        if self.render and (values := request.headers.getlist("x-forwarded-for")):
            address = values[-1].rsplit(",", 1)[-1].strip()
        try:
            network = ip_network(address)
            if network.version == 6:
                network = network.supernet(new_prefix=64)
            label = network.network_address.packed
        except ValueError:
            label = b"unknown"
        return blake2s(label, key=self.salt, digest_size=16).digest()

    def returning(self, request):
        with self.lock:
            workspace = self.workspaces.get(digest(request.cookies.get(COOKIE, "")))
            return bool(workspace and workspace.expires > monotonic())

    def allow(self, request):
        now = monotonic()
        token = request.cookies.get(COOKIE, "")
        with self.lock:
            if not self.requests.take(now):
                return False
            if request.url.path == "/auth/demo" and request.method == "POST":
                return self.starts.take(now)
            workspace = self.workspaces.get(digest(token))
            if not workspace:
                return True
            return workspace.requests.take(now) and (
                request.method == "GET" or workspace.writes.take(now)
            )

    def collect(self):
        # Failed drops stay in the capacity budget and are retried next sweep.
        with self.lock:
            for key, workspace in list(self.workspaces.items()):
                if workspace.expires <= monotonic() and not workspace.active:
                    self.retired.add(workspace.schema)
                    del self.workspaces[key]
            pending = list(self.retired)
        for schema in pending:
            try:
                with self.sessions.begin() as db:
                    db.execute(DropSchema(schema, cascade=True, if_exists=True))
            except SQLAlchemyError:
                logging.getLogger(__name__).warning("Demo cleanup deferred")
            else:
                with self.lock:
                    self.retired.discard(schema)

    def cleanup(self):
        if self.building.acquire(blocking=False):
            try:
                self.collect()
            finally:
                self.building.release()

    def start(self, request, response):
        from app.auth import issue
        from app.db import User
        from app.seed import seed

        # Alembic uses a process-global operation context. Limit expensive provisioning.
        if not self.building.acquire(timeout=3):
            raise HTTPException(429, RETRY, headers={"Retry-After": "60"})
        try:
            self.collect()
            network = self.network_key(request)
            previous = digest(request.cookies.get(COOKIE, ""))
            with self.lock:
                count = sum(
                    space.network == network and key != previous
                    for key, space in self.workspaces.items()
                )
                if count >= MAX_PER_NETWORK:
                    raise HTTPException(
                        429,
                        "This network has several open demos. Sign out of one or try again later.",
                        headers={"Retry-After": "60"},
                    )
                if len(self.workspaces) + len(self.retired) >= MAX_WORKSPACES:
                    raise HTTPException(
                        429,
                        "All demo spaces are in use. Please try again shortly.",
                        headers={"Retry-After": "60"},
                    )
            schema = uid("visitor")
            token = secrets.token_urlsafe(32)
            with self.sessions() as db:
                db.info.update(request_id=uid("req"), settings=self.settings)
                db.execute(CreateSchema(schema))
                # Start inside the uncommitted schema. Migration, fixtures and login
                # become visible together or are rolled back together.
                db.execute(select(func.set_config("search_path", schema, True)))
                db.info["visitor_schema"] = schema
                config = Config("alembic.ini")
                config.attributes["connection"] = db.connection()
                command.upgrade(config, "head")
                seed(db, self.settings)
                account = db.scalar(select(User).where(User.demo.is_(True)))
                result = issue(account, db, response, request, token=token)
            with self.lock:
                self.workspaces[digest(token)] = Workspace(
                    schema, monotonic() + self.settings.session_minutes * 60, network
                )
                self._expire(request)
            return result
        finally:
            self.building.release()

    def _expire(self, request):
        old = self.workspaces.get(digest(request.cookies.get(COOKIE, "")))
        if old:
            old.expires = 0

    def logout(self, request):
        with self.lock:
            self._expire(request)

    @contextmanager
    def scoped(self, request):
        key = digest(request.cookies.get(COOKIE, ""))
        with self.lock:
            workspace = self.workspaces.get(key)
            if not workspace or workspace.expires <= monotonic():
                raise HTTPException(401, "Demo session expired")
            workspace.active += 1
        try:
            with self.sessions() as db:
                bind(db, workspace.schema)
                yield db
        finally:
            with self.lock:
                workspace.active -= 1


@asynccontextmanager
async def lifespan(app):
    if not app.state.settings.hosted:
        yield
        return
    stop = asyncio.Event()

    async def sweep():
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=30)
            except TimeoutError:
                await asyncio.to_thread(app.state.visitors.cleanup)

    task = asyncio.create_task(sweep())
    try:
        yield
    finally:
        stop.set()
        await task
