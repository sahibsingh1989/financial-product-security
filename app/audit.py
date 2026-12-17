"""Record only server-defined fields. Resolve rule windows in database order."""

from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Event, uid
from app.detection import WATCHED, detect


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def record(
    db: Session,
    kind: str,
    actor: str | None,
    outcome: str = "success",
    *,
    resource: str | None = None,
    payment=None,
    subject: str | None = None,
    at=None,
) -> Event:
    subject = subject or actor or "anonymous"
    if kind in WATCHED:
        # Assign the timestamp only after earlier observations by this subject commit.
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(subject))))
    event = Event(
        id=uid("evt"),
        created_at=at,
        kind=kind,
        actor_id=actor,
        outcome=outcome,
        subject=subject,
        resource_id=resource,
        correlation_id=db.info.setdefault("request_id", uid("req")),
        transaction_id=payment.id if payment else None,
        amount_cents=payment.amount_cents if payment else None,
    )
    db.add(event)
    db.flush()
    detect(db, event)
    return event


def reject(db: Session, code: int, detail: str, kind: str, actor: str | None, **fields):
    from fastapi import HTTPException

    # A rejection is a fresh, committed unit of work even if posting failed halfway.
    db.rollback()
    record(db, kind, actor, "rejected", **fields)
    db.commit()
    raise HTTPException(code, detail)
