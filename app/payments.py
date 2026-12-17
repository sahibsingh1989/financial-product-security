"""Post once, lock consistently, and commit the payment, legs, balances and event together."""

from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.audit import digest, record, reject
from app.auth import DB, Actor
from app.db import FUND, MAX_BALANCE, Alert, Entry, Payment, User, Wallet

router = APIRouter(tags=["Payments"])
Key = Annotated[
    str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_.:-]{8,128}$")
]
AccountID = Annotated[str, Field(pattern=r"^acc_[0-9a-f]{32}$")]


class Deposit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination_id: AccountID
    amount_cents: Annotated[StrictInt, Field(gt=0, le=100_000_000)]


class Transfer(Deposit):
    source_id: AccountID


def posting(
    db: Session, actor: str, body: Deposit, key: str, *, at=None
) -> tuple[Payment, bool]:
    """The caller owns the success commit. Reject always rolls back before logging."""
    source = body.source_id if isinstance(body, Transfer) else FUND
    target = body.destination_id
    amount = body.amount_cents
    kind = "deposit" if source == FUND else "transfer"
    hashed = digest(key)
    # Serialize this actor's key decisions, including concurrent different payloads.
    db.execute(select(User.id).where(User.id == actor).with_for_update(key_share=True))
    existing = db.scalar(
        select(Payment).where(Payment.actor_id == actor, Payment.key_digest == hashed)
    )
    if existing:
        if (source, target, amount) != (
            existing.source_id,
            existing.destination_id,
            existing.amount_cents,
        ):
            reject(
                db,
                409,
                "Idempotency key already used",
                "key_conflict",
                actor,
                payment=existing,
                resource=existing.id,
            )
        record(
            db,
            "payment_replay",
            actor,
            "duplicate",
            payment=existing,
            resource=existing.id,
        )
        return existing, True
    if source == target:
        reject(db, 422, "Choose two different accounts", "payment_rejected", actor)
    rows = db.scalars(
        select(Wallet)
        .where(Wallet.id.in_([source, target]))
        .order_by(Wallet.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    accounts = {w.id: w for w in rows}
    controlled = target if kind == "deposit" else source
    if controlled not in accounts or accounts[controlled].user_id != actor:
        reject(
            db, 404, "Account not found", "account_denied", actor, resource=controlled
        )
    if target not in accounts:
        reject(db, 404, "Account not found", "payment_rejected", actor, resource=target)
    debit, credit = accounts[source], accounts[target]
    if source != FUND and debit.balance_cents < amount:
        reject(
            db, 409, "Insufficient funds", "insufficient_funds", actor, resource=source
        )
    if credit.balance_cents + amount > MAX_BALANCE:
        reject(
            db,
            409,
            "Balance limit reached",
            "payment_rejected",
            actor,
            resource=controlled,
        )
    payment = Payment(
        actor_id=actor,
        kind=kind,
        source_id=source,
        destination_id=target,
        amount_cents=amount,
        key_digest=hashed,
        created_at=at,
    )
    debit.balance_cents -= amount
    credit.balance_cents += amount
    db.add(payment)
    db.flush()
    for account, delta in ((source, -amount), (target, amount)):
        db.add(
            Entry(
                account_id=account,
                transaction_id=payment.id,
                change_cents=delta,
                created_at=payment.created_at,
            )
        )
    record(db, kind, actor, payment=payment, resource=controlled, at=at)
    return payment, False


def present(p: Payment):
    return dict(
        id=p.id,
        kind=p.kind,
        source_id=p.source_id,
        destination_id=p.destination_id,
        amount_cents=p.amount_cents,
        status=p.status,
        created_at=p.created_at.astimezone(UTC),
    )


def submit(db: Session, user: User, body: Deposit, key: str):
    actor = user.id
    try:
        item, replayed = posting(db, actor, body, key)
        result = {**present(item), "replayed": replayed}
        db.commit()
        return result
    except SQLAlchemyError:
        reject(
            db,
            503,
            "Posting unavailable. Retry with the same key.",
            "posting_failed",
            actor,
        )


@router.post("/deposits")
def deposit(body: Deposit, user: Actor, db: DB, key: Key):
    return submit(db, user, body, key)


@router.post("/transfers")
def transfer(body: Transfer, user: Actor, db: DB, key: Key):
    return submit(db, user, body, key)


def history(actor: str):
    owned = select(Wallet.id).where(Wallet.user_id == actor)
    return select(Payment).where(
        or_(Payment.source_id.in_(owned), Payment.destination_id.in_(owned))
    )


@router.get("/transactions")
def transactions(user: Actor, db: DB):
    return [
        present(p)
        for p in db.scalars(history(user.id).order_by(Payment.created_at.desc()))
    ]


def details(db: Session, item: Payment, privileged: bool):
    legs = db.scalars(
        select(Entry)
        .where(Entry.transaction_id == item.id)
        .order_by(Entry.change_cents)
    )
    result = {
        **present(item),
        "entries": [
            dict(id=e.id, account_id=e.account_id, change_cents=e.change_cents)
            for e in legs
        ],
    }
    if privileged:
        result["alerts"] = list(
            db.scalars(select(Alert.id).where(Alert.transaction_id == item.id))
        )
    return result


@router.get("/transactions/{transaction_id}")
def transaction(transaction_id: str, user: Actor, db: DB):
    item = db.scalar(history(user.id).where(Payment.id == transaction_id))
    if not item:
        reject(
            db,
            404,
            "Transaction not found",
            "transaction_denied",
            user.id,
            resource=transaction_id if valid_reference(transaction_id, "txn") else None,
        )
    return details(db, item, user.role in ("admin", "analyst"))


def valid_reference(value: str, prefix: str) -> bool:
    import re

    return bool(re.fullmatch(prefix + r"_[a-f0-9]{32}", value))
