"""Exercise the public experience with real PostgreSQL sessions and a trusted test host."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from conftest import WRITE, pay
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app import hosted
from app.audit import digest
from app.config import Settings
from app.db import Event, User
from app.main import create_app

HOST = "preview.example.org"
URL = "https://" + HOST


@pytest.fixture
def demo(sessions):
    app = create_app(
        sessions=sessions,
        settings=Settings(hosted=True, session_minutes=20, allowed_hosts=(HOST,)),
    )
    try:
        yield app
    finally:
        registry = app.state.visitors
        for workspace in registry.workspaces.values():
            workspace.expires = 0
        registry.cleanup()
        assert not registry.workspaces and not registry.retired


def visit(app):
    return TestClient(app, base_url=URL, headers=WRITE)


def begin(client):
    response = client.post("/auth/demo", json={})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "analyst"
    return response


def overview(c):
    result = c.get("/security/overview")
    assert result.status_code == 200
    return result.json()


def test_hosted_settings_fail_closed(monkeypatch):
    for key in (
        "DEMO_MODE",
        "ALLOWED_HOSTS",
        "RENDER_EXTERNAL_HOSTNAME",
        "SECURE_COOKIE",
        "AI_API_KEY",
        "SESSION_MINUTES",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "hosted-demo")
    monkeypatch.setenv("AI_PROVIDER", "demo")
    with pytest.raises(ValueError):
        Settings.load()
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", HOST)
    cfg = Settings.load()
    assert cfg.hosted and not cfg.demo and cfg.secure_cookie
    assert cfg.allowed_hosts == (HOST,)
    for key, value in [
        ("ALLOWED_HOSTS", "*"),
        ("ALLOWED_HOSTS", "*.example.com"),
        ("ALLOWED_HOSTS", "https://demo.example"),
        ("ALLOWED_HOSTS", "testserver"),
        ("AI_PROVIDER", "compatible"),
        ("DEMO_MODE", "true"),
        ("AI_API_KEY", "unused"),
        ("SECURE_COOKIE", "false"),
        ("SESSION_MINUTES", "31"),
    ]:
        with monkeypatch.context() as patch:
            patch.setenv(key, value)
            with pytest.raises(ValueError):
                Settings.load()


def test_hosted_access_and_cookie(demo, sessions):
    with TestClient(demo, base_url=URL) as c:
        assert c.get("/config").json()["returning"] is False
        assert c.get("/ready").status_code == 200
        assert c.get("/health", headers={"Host": "outside.example"}).status_code == 400
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert c.get(path).status_code == 404
        for path in ("/auth/register", "/auth/login"):
            assert c.post(path, headers=WRITE, json={}).status_code == 404
        assert c.get("/accounts").status_code == 401
        assert c.post("/auth/demo").status_code == 403
        assert (
            c.post(
                "/auth/demo", headers={**WRITE, "Origin": "https://outside.example"}
            ).status_code
            == 403
        )
        assert (
            c.post(
                "/auth/demo", headers={**WRITE, "Sec-Fetch-Site": "cross-site"}
            ).status_code
            == 403
        )
        assert not demo.state.visitors.workspaces
        c.headers.update(WRITE)
        r = begin(c)
        assert c.get("/config").json()["returning"] is True
        assert all(
            x in r.headers["set-cookie"]
            for x in ("__Host-", "HttpOnly", "Secure", "Path=/", "SameSite=strict")
        )
        assert "domain=" not in r.headers["set-cookie"].lower()
        assert "strict-transport-security" in r.headers
        assert (
            c.post(
                "/accounts", json={"owner": "Private label", "currency": "USD"}
            ).status_code
            == 403
        )
        assert c.post("/security/reconcile").status_code == 403
        assert c.post("/transfers", json={}).status_code == 422
        assert overview(c)["events"][0]["kind"] == "payment_invalid"
    with sessions() as db:
        assert not db.scalar(select(User)) and not db.scalar(select(Event))


def test_two_visitors_cannot_share_data_or_change_each_others_case(demo):
    with visit(demo) as a, visit(demo) as b:
        gate = Barrier(2)

        def enter(c):
            gate.wait(timeout=10)
            return begin(c).json()["id"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert len(set(pool.map(enter, [a, b]))) == 2
        first = a.get("/accounts").json()
        second = b.get("/accounts").json()
        assert len(first) == len(second) == 3
        assert sum(i["balance_cents"] for i in first) == 5888300
        assert {i["account_id"] for i in first}.isdisjoint(
            {i["account_id"] for i in second}
        )
        src, dst = (i["account_id"] for i in first[:2])
        other = second[0]["account_id"]
        assert b.get("/accounts/" + src).status_code == 404
        assert pay(a, other, 100, src).status_code == 404
        assert pay(b, other, 100, src).status_code == 404
        assert len(a.get("/transactions").json()) == 37
        tx = pay(a, dst, 750000, src, key="same-in-each-demo").json()
        alert = overview(a)["alerts"][0]
        assert alert["transaction_id"] == tx["id"]
        path = "/security/alerts/" + alert["id"]
        assert a.patch(path, json={"status": "investigating"}).status_code == 200
        assert a.post(path + "/investigate").status_code == 201
        assert b.get(path).status_code == 404
        assert b.patch(path, json={"status": "resolved"}).status_code == 404
        assert b.post(path + "/investigate").status_code == 404
        assert b.get(path + "/transactions/" + tx["id"]).status_code == 404
        assert b.get("/transactions/" + tx["id"]).status_code == 404
        assert b.get("/accounts").json() == second
        assert overview(b)["reports"] == []
        assert a.get(path).json()["status"] == "investigating"
        again = pay(b, other, 125, key="same-in-each-demo")
        assert again.status_code == 200 and not again.json()["replayed"]
        assert (
            a.get("/accounts").json()[0]["balance_cents"]
            == first[0]["balance_cents"] - 750000
        )


def test_reset_expiry_logout_and_cleanup(demo, engine):
    registry = demo.state.visitors
    with visit(demo) as c, visit(demo) as stolen:
        begin(c)
        original = c.cookies.get(hosted.COOKIE)
        stolen.cookies.set(hosted.COOKIE, original)
        first = registry.workspaces[digest(original)]
        assert inspect(engine).has_schema(first.schema)
        begin(c)
        assert stolen.get("/accounts").status_code == 401
        registry.cleanup()
        assert not inspect(engine).has_schema(first.schema)
        workspace = registry.workspaces[digest(c.cookies.get(hosted.COOKIE))]
        workspace.expires = 0
        assert c.get("/auth/me").status_code == 401
        begin(c)
        assert not inspect(engine).has_schema(workspace.schema)
        assert c.post("/auth/logout").status_code == 204
        assert c.get("/security/overview").status_code == 401
        registry.cleanup()
        assert not registry.workspaces


def test_start_write_and_capacity_limits_recover(demo, monkeypatch):
    registry = demo.state.visitors
    with visit(demo) as a, visit(demo) as b:
        begin(a)
        monkeypatch.setattr(hosted, "MAX_WORKSPACES", 1)
        assert b.post("/auth/demo").status_code == 429
        workspace = next(iter(registry.workspaces.values()))
        workspace.writes = hosted.Budget(1)
        assert (
            a.patch("/security/alerts/unknown", json={"status": "open"}).status_code
            == 404
        )
        limited = a.post("/deposits", headers={"X-Forwarded-For": "192.0.2.1"})
        assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
        assert a.get("/accounts").status_code == 200
        workspace.expires = 0
        begin(b)
        registry.starts = hosted.Budget(0)
        assert b.post("/auth/demo").status_code == 429
        assert b.get("/health").status_code == 200
        minute = hosted.Budget(1)
        assert minute.take(0) and not minute.take(59) and minute.take(60)


def test_network_capacity_ignores_spoofed_headers_and_allows_reset(demo, monkeypatch):
    monkeypatch.setattr(hosted, "MAX_PER_NETWORK", 1)
    registry = demo.state.visitors
    registry.render = False
    with visit(demo) as a, visit(demo) as b:
        begin(a)
        b.headers["X-Forwarded-For"] = "192.0.2.30"
        assert b.post("/auth/demo").status_code == 429
        begin(a)
        assert a.get("/accounts").status_code == 200
        assert a.post("/auth/logout").status_code == 204
        assert a.get("/config").json()["returning"] is False
        begin(b)


def test_render_capacity_uses_last_proxy_address_and_groups_ipv6(demo, monkeypatch):
    monkeypatch.setattr(hosted, "MAX_PER_NETWORK", 1)
    demo.state.visitors.render = True
    with visit(demo) as a, visit(demo) as b:
        a.headers["X-Forwarded-For"] = "192.0.2.1, 2001:db8::a"
        b.headers["X-Forwarded-For"] = "192.0.2.2, 2001:db8::b"
        begin(a)
        assert b.post("/auth/demo").status_code == 429
        b.headers["X-Forwarded-For"] = "192.0.2.1, 2001:db8:1::a"
        begin(b)


def test_failed_seed_leaves_no_workspace(demo, engine, monkeypatch):
    from app import seed

    before = set(inspect(engine).get_schema_names())

    def fail(db, cfg):
        raise RuntimeError("fixture failure")

    with visit(demo) as c:
        with monkeypatch.context() as patch:
            patch.setattr(seed, "seed", fail)
            with pytest.raises(RuntimeError, match="fixture failure"):
                c.post("/auth/demo")
        assert set(inspect(engine).get_schema_names()) == before
        assert not demo.state.visitors.workspaces and not c.cookies
        begin(c)
