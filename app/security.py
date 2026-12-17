"""Analyst-only review of deterministic findings, with a separate admin audit."""

from datetime import UTC
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app import investigation
from app.audit import record, reject
from app.auth import DB, Reviewer, analyst, current
from app.db import Alert, Entry, Event, Investigation, Payment, Wallet
from app.payments import details, present

router = APIRouter(prefix="/security", tags=["Security operations"])


def event_view(e: Event):
    return dict(
        id=e.id,
        created_at=e.created_at.astimezone(UTC),
        kind=e.kind,
        outcome=e.outcome,
        actor_id=e.actor_id,
        resource_id=e.resource_id,
        transaction_id=e.transaction_id,
        amount_cents=e.amount_cents,
        correlation_id=e.correlation_id,
    )


def alert_view(a: Alert):
    return dict(
        id=a.id,
        created_at=a.created_at.astimezone(UTC),
        score=a.score,
        severity=a.severity,
        rules=a.rules,
        status=a.status,
        transaction_id=a.transaction_id,
        account_id=a.account_id,
        event_id=a.event_id,
    )


def report_view(i: Investigation):
    return dict(
        id=i.id,
        alert_id=i.alert_id,
        provider=i.provider,
        model=i.model,
        created_at=i.created_at.astimezone(UTC),
        report=i.report,
    )


def fetch(db, alert_id, lock=False):
    result = db.get(Alert, alert_id, with_for_update=lock, populate_existing=True)
    if not result:
        raise HTTPException(404, "Alert not found")
    return result


def evidence(db, alert):
    events = {
        e.id: e for e in db.scalars(select(Event).where(Event.id.in_(alert.evidence)))
    }
    payments = list(
        db.scalars(
            select(Payment)
            .where(
                Payment.id.in_(
                    [e.transaction_id for e in events.values() if e.transaction_id]
                )
            )
            .order_by(Payment.created_at.desc())
        )
    )
    return [events[k] for k in alert.evidence if k in events], payments


@router.get("/overview")
def overview(user: Reviewer, db: DB):
    alerts = db.scalars(select(Alert).order_by(Alert.created_at.desc())).all()
    events = db.scalars(select(Event).order_by(Event.created_at.desc()).limit(100))
    reports = db.scalars(
        select(Investigation).order_by(Investigation.created_at.desc()).limit(50)
    )
    return {
        "alerts": [alert_view(a) for a in alerts],
        "events": [event_view(e) for e in events],
        "reports": [report_view(i) for i in reports],
    }


@router.get("/alerts/{alert_id}")
def alert_detail(alert_id: str, user: Reviewer, db: DB):
    alert = fetch(db, alert_id)
    events, payments = evidence(db, alert)
    reports = db.scalars(
        select(Investigation)
        .where(Investigation.alert_id == alert.id)
        .order_by(Investigation.created_at.desc())
    )
    return {
        **alert_view(alert),
        "events": [event_view(e) for e in events],
        "transactions": [present(p) for p in payments],
        "reports": [report_view(i) for i in reports],
    }


@router.get("/alerts/{alert_id}/transactions/{payment_id}")
def linked_ledger(alert_id: str, payment_id: str, user: Reviewer, db: DB):
    _, payments = evidence(db, fetch(db, alert_id))
    for p in payments:
        if p.id == payment_id:
            record(db, "evidence_viewed", user.id, payment=p, resource=alert_id)
            result = details(db, p, True)
            db.commit()
            return result
    reject(db, 404, "Transaction not found", "transaction_denied", user.id)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "investigating", "resolved"]


@router.patch("/alerts/{alert_id}")
def update(alert_id: str, body: Review, user: Reviewer, db: DB):
    alert = fetch(db, alert_id, True)
    alert.status = body.status
    record(db, "alert_" + body.status, user.id, resource=alert_id)
    db.commit()
    return alert_view(alert)


@router.post("/alerts/{alert_id}/investigate", status_code=201)
def investigate(alert_id: str, user: Reviewer, db: DB, request: Request):
    actor = user.id
    mode = db.info["settings"].provider
    alert = fetch(db, alert_id)
    try:
        context = investigation.minimize(alert, *evidence(db, alert))
        record(db, "investigation_started", actor, resource=alert_id)
        db.commit()  # No database transaction or lock while waiting for a provider.
        model, report = investigation.investigate(mode, context)
    except investigation.ProviderError:
        reject(
            db,
            503,
            "Investigation unavailable. Review the evidence manually.",
            "investigation_failed",
            actor,
            resource=alert_id,
        )
    db.expire_all()
    # A session can expire, be revoked or lose privileges during a provider call.
    analyst(current(request, db), db)
    row = Investigation(
        alert_id=alert_id,
        analyst_id=actor,
        provider=mode,
        model=model,
        report=report.model_dump(),
    )
    db.add(row)
    db.flush()
    record(db, "investigation_saved", actor, resource=row.id)
    db.commit()
    return report_view(row)


@router.post("/reconcile")
def reconcile(user: Reviewer, db: DB):
    if user.role != "admin":
        reject(db, 403, "Administrator required", "privilege_denied", user.id)
    sums = (
        select(Entry.account_id, func.sum(Entry.change_cents).label("total"))
        .group_by(Entry.account_id)
        .subquery()
    )
    rows = db.execute(
        select(
            Wallet.id, Wallet.balance_cents, func.coalesce(sums.c.total, 0)
        ).outerjoin(sums, Wallet.id == sums.c.account_id)
    ).all()
    mismatches = [key for key, balance, total in rows if balance != total]
    record(
        db,
        "reconciliation",
        user.id,
        "mismatch" if mismatches else "success",
        resource="ledger",
    )
    db.commit()
    return {"accounts_checked": len(rows), "mismatches": mismatches}
