from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from conftest import TEST_PASSPHRASE, WRITE, pay, signup, wallet
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.auth import COOKIE
from app.db import Entry, Event, Login, Payment, User, Wallet, now
from app.main import create_app


def state(db):
    return {row.id: row.balance_cents for row in db.scalars(select(Wallet))}


def test_persisted_balanced_journal_and_history(client, sessions, application):
    a, b = wallet(client), wallet(client, "Reserve")
    p = pay(client, a, 2050).json()
    q = pay(client, b, 1050, a).json()
    with TestClient(
        create_app(sessions=sessions, settings=application.state.settings),
        cookies=client.cookies,
    ) as restarted:
        assert restarted.get(f"/accounts/{a}/balance").json()["balance_cents"] == 1000
        assert [t["id"] for t in restarted.get("/transactions").json()] == [
            q["id"],
            p["id"],
        ]
        t = restarted.get("/transactions/" + q["id"]).json()
        assert [e["change_cents"] for e in t["entries"]] == [-1050, 1050]
    with sessions() as db:
        assert state(db) == {a: 1000, b: 1050, "system_funding": -2050}
        for account, amount in state(db).items():
            assert (
                db.scalar(
                    select(func.sum(Entry.change_cents)).where(
                        Entry.account_id == account
                    )
                )
                == amount
            )
        for item in db.scalars(select(Payment)):
            legs = db.scalars(
                select(Entry.change_cents).where(Entry.transaction_id == item.id)
            ).all()
            assert sorted(legs) == [-item.amount_cents, item.amount_cents]


def test_authentication_expiry_privilege_and_logout(client, application, sessions):
    with TestClient(application, headers=WRITE) as public:
        assert public.get("/accounts").status_code == 401
        bad = {"username": "tester", "password": TEST_PASSPHRASE + "-wrong"}
        assert public.post("/auth/login", json=bad).status_code == 401
        assert (
            public.post("/auth/register", json={**bad, "role": "admin"}).status_code
            == 422
        )
        assert public.post(
            "/auth/login", json={**bad, "username": "absent"}
        ).json() == {"detail": "Invalid credentials"}
    token = client.cookies.get(COOKIE)
    with sessions.begin() as db:
        assert db.scalar(select(User.password_hash)).startswith("$argon2id$")
        login = db.scalar(select(Login))
        assert login.digest != token
        login.expires_at = now() - timedelta(minutes=1)
    assert client.get("/accounts").status_code == 401
    assert (
        client.post(
            "/auth/login",
            json={"username": "tester", "password": TEST_PASSPHRASE},
        ).status_code
        == 200
    )
    active = client.cookies.get(COOKIE)
    assert client.post("/auth/logout").status_code == 204
    client.cookies.set(COOKIE, active)
    assert client.get("/auth/me").status_code == 401


def test_cross_user_access_and_no_cookie_only_writes(client, application):
    mine = wallet(client)
    payment = pay(client, mine, 1500).json()
    with TestClient(application, headers=WRITE) as other:
        signup(other, "other")
        theirs = wallet(other)
        for path in (
            "/accounts/" + mine,
            "/accounts/" + mine + "/balance",
            "/transactions/" + payment["id"],
        ):
            assert other.get(path).status_code == 404
        assert other.get("/transactions").json() == []
        assert pay(other, mine, 100).status_code == 404
        assert pay(other, theirs, 100, mine).status_code == 404
        assert pay(client, theirs, 300, mine).status_code == 200
        assert len(other.get("/transactions").json()) == 1
        assert other.get("/accounts/" + theirs).json()["balance_cents"] == 300
    with TestClient(application, cookies=client.cookies) as browser:
        assert (
            browser.post(
                "/accounts", json={"owner": "Forged", "currency": "USD"}
            ).status_code
            == 403
        )


def test_rejections_and_conflicts(client, sessions):
    a, b = wallet(client), wallet(client)
    for bad in (-1, 0, True, "10", 1.1, 100000001):
        assert pay(client, a, bad).status_code == 422
    assert pay(client, b, 1, a).status_code == 409
    assert pay(client, a, 1, a).status_code == 422
    assert (
        client.post(
            "/deposits", json={"destination_id": a, "amount_cents": 100}
        ).status_code
        == 422
    )
    first = pay(client, a, 250, key="deposit-1").json()
    repeat = pay(client, a, 250, key="deposit-1").json()
    assert repeat["replayed"] and repeat["id"] == first["id"]
    assert pay(client, a, 251, key="deposit-1").status_code == 409
    assert pay(client, b, 250, a, key="deposit-1").status_code == 409
    with sessions() as db:
        assert state(db)[a] == 250 and state(db)[b] == 0
        assert db.scalar(select(func.count(Payment.id))) == 1
        assert {
            "insufficient_funds",
            "payment_replay",
            "key_conflict",
            "payment_invalid",
        } <= set(db.scalars(select(Event.kind)))


def test_rollback_on_second_stage_failure(client, engine, sessions):
    a, b = wallet(client), wallet(client)
    pay(client, a, 300)

    def fail_leg(conn, cursor, statement, params, context, many):
        if statement.startswith("INSERT INTO ledger_entries"):
            raise OperationalError("injected ledger failure", None, None)

    event.listen(engine, "before_cursor_execute", fail_leg)
    try:
        assert pay(client, b, 220, a).status_code == 503
    finally:
        event.remove(engine, "before_cursor_execute", fail_leg)
    with sessions() as db:
        assert state(db) == {a: 300, b: 0, "system_funding": -300}
        assert db.scalar(select(func.count(Payment.id))) == 1
        assert db.scalar(select(func.count(Entry.id))) == 2
        assert (
            db.scalar(select(Event).where(Event.kind == "posting_failed")).outcome
            == "rejected"
        )


def test_commit_guards(client, sessions):
    a, b = wallet(client), wallet(client)
    pay(client, a, 100)
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.execute(update(Entry).values(change_cents=1))
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.get(Wallet, a).balance_cents = 200
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.add(
            Payment(
                kind="transfer",
                source_id=a,
                destination_id=b,
                amount_cents=5,
                actor_id=db.get(Wallet, a).user_id,
                key_digest="incomplete",
            )
        )
    with sessions() as db:
        assert state(db)[a] == 100 and db.scalar(select(func.count(Payment.id))) == 1


@pytest.mark.parametrize(
    "same_key", [True, False], ids=["concurrent-retry", "concurrent-overspend"]
)
def test_concurrent_postgres_spends(client, application, sessions, same_key):
    a, b = wallet(client), wallet(client)
    pay(client, a, 1000)
    barrier = Barrier(5, timeout=15)

    def spend(index):
        with TestClient(application, headers=WRITE, cookies=client.cookies) as other:
            barrier.wait()
            return pay(
                other, b, 800, a, key="shared-key" if same_key else f"attempt-{index}"
            )

    with ThreadPoolExecutor(max_workers=5) as workers:
        results = list(workers.map(spend, range(5)))
    if same_key:
        assert all(r.status_code == 200 for r in results)
        assert sum(r.json()["replayed"] for r in results) == 4
        assert len({r.json()["id"] for r in results}) == 1
    else:
        assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409]
    with sessions() as db:
        assert state(db) == {a: 200, b: 800, "system_funding": -1000}
        assert db.scalar(select(func.count(Entry.id))) == 4
