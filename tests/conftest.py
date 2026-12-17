"""Use a disposable schema on a dedicated *_test database. Never reset the demo."""

import os
import secrets
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db import User
from app.main import create_app

WRITE = {"X-Requested-With": "Meridian"}
TEST_PASSPHRASE = secrets.token_urlsafe(24)


@pytest.fixture(scope="session")
def engine():
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if (
        not url.database
        or not url.database.endswith("_test")
        or url.get_backend_name() != "postgresql"
    ):
        raise RuntimeError("Use a dedicated PostgreSQL database ending in _test")
    schema = "qa_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    test_url = url.update_query_dict({"options": "-csearch_path=" + schema})
    database = create_engine(test_url, hide_parameters=True)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", test_url.render_as_string(hide_password=False))
            command.upgrade(Config("alembic.ini"), "head")
        yield database
    finally:
        database.dispose()
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.fixture
def sessions(engine):
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE users,accounts,sessions,transactions,ledger_entries,security_events,security_alerts,investigations"
            )
        )
        conn.execute(
            text(
                "INSERT INTO accounts (id,owner,currency,balance_cents,created_at) VALUES ('system_funding','Simulation funding','USD',0,now())"
            )
        )
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def application(sessions):
    return create_app(sessions=sessions, settings=Settings(secure_cookie=False))


def signup(client, name="tester"):
    response = client.post(
        "/auth/register", json={"username": name, "password": TEST_PASSPHRASE}
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def client(application):
    with TestClient(application, headers=WRITE) as c:
        signup(c)
        yield c


@pytest.fixture
def reviewer(client, sessions):
    with sessions.begin() as db:
        db.get(User, client.get("/auth/me").json()["id"]).role = "analyst"
    return client


def wallet(c, label="Test User"):
    response = c.post("/accounts", json={"owner": label, "currency": "USD"})
    assert response.status_code == 201
    return response.json()["account_id"]


def pay(c, to, amount, src=None, key=None):
    body = {"destination_id": to, "amount_cents": amount}
    if src:
        body["source_id"] = src
    return c.post(
        "/transfers" if src else "/deposits",
        json=body,
        headers={"Idempotency-Key": key or uuid4().hex},
    )
