"""Persist account labels independently of the authenticated account owner."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record, reject
from app.db import Wallet
from app.models import Account, AccountCreate
from app.payments import valid_reference


def as_account(row: Wallet) -> Account:
    return Account(
        account_id=row.id,
        owner=row.owner,
        currency=row.currency,
        balance_cents=row.balance_cents,
    )


def create(db: Session, actor: str, request: AccountCreate) -> Account:
    row = Wallet(user_id=actor, **request.model_dump())
    db.add(row)
    db.flush()
    record(db, "account_created", actor, resource=row.id)
    db.commit()
    return as_account(row)


def get(db: Session, actor: str, account_id: str) -> Account:
    row = db.scalar(
        select(Wallet).where(Wallet.user_id == actor, Wallet.id == account_id)
    )
    if row is None:
        reject(
            db,
            404,
            "Account not found",
            "account_denied",
            actor,
            resource=account_id if valid_reference(account_id, "acc") else None,
        )
    return as_account(row)


def owned(db: Session, actor: str):
    return [
        as_account(row)
        for row in db.scalars(
            select(Wallet)
            .where(Wallet.user_id == actor)
            .order_by(Wallet.created_at, Wallet.id)
        )
    ]
