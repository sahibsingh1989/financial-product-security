"""Small, deterministic, explainable rules. Scores only prioritize human review."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Alert, Event, Wallet, uid

WEIGHTS = {
    "large_amount": 70,
    "rapid_transfers": 45,
    "failed_logins": 55,
    "repeated_denials": 65,
    "fast_outflow": 55,
    "replayed_request": 25,
    "key_conflict": 50,
}
WATCHED = {
    "deposit",
    "transfer",
    "account_denied",
    "transaction_denied",
    "login_failed",
    "payment_replay",
    "key_conflict",
}


def severity(score: int) -> str:
    if score >= 90:
        return "critical"
    if score >= 65:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


def detect(db: Session, event: Event):
    if event.kind not in WATCHED:
        return
    cfg = db.info["settings"]
    start = event.created_at - timedelta(seconds=cfg.window_seconds)
    # Serialize window evaluations even for a failed login without a user row.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(event.subject))))
    rules = []
    evidence = [event.id]

    def recent(kinds, limit, *, same_account=False):
        query = select(Event).where(
            Event.subject == event.subject,
            Event.kind.in_(kinds),
            Event.created_at.between(start, event.created_at),
            Event.id != event.id,
        )
        if same_account:
            query = query.where(Event.resource_id == event.resource_id)
        return db.scalars(query.order_by(Event.created_at.desc()).limit(limit)).all()

    def count_rule(kinds, threshold, rule):
        previous = recent(kinds, threshold - 1)
        if len(previous) + 1 >= threshold:
            rules.append(rule)
            evidence.extend(item.id for item in previous)

    if event.kind in {"transfer", "deposit"} and event.amount_cents >= cfg.large_cents:
        rules.append("large_amount")
    if event.kind == "transfer":
        count_rule(["transfer"], cfg.burst_count, "rapid_transfers")
        deposits = recent(["deposit"], 1, same_account=True)
        if (
            deposits
            and event.amount_cents * 100
            >= deposits[0].amount_cents * cfg.outflow_percent
        ):
            rules.append("fast_outflow")
            evidence.append(deposits[0].id)
    if event.kind == "login_failed":
        count_rule(["login_failed"], cfg.denial_count, "failed_logins")
    if event.kind in {"account_denied", "transaction_denied"}:
        count_rule(
            ["account_denied", "transaction_denied"],
            cfg.denial_count,
            "repeated_denials",
        )
    if event.kind == "payment_replay" and cfg.flag_replays:
        rules.append("replayed_request")
    if event.kind == "key_conflict" and cfg.flag_replays:
        rules.append("key_conflict")
    if not rules:
        return

    # Independent large postings always get a case. Collapse identical bursts or
    # retries for the same payment, retaining each additional event in the audit.
    if "large_amount" not in rules:
        query = select(Alert).where(
            Alert.subject == event.subject,
            Alert.created_at.between(start, event.created_at),
        )
        if event.kind in {"payment_replay", "key_conflict"}:
            query = query.where(Alert.transaction_id == event.transaction_id)
        if any(other.rules == rules for other in db.scalars(query)):
            return
    score = min(100, sum(WEIGHTS[rule] for rule in rules))
    wallet = (
        db.get(Wallet, event.resource_id)
        if event.resource_id and event.resource_id.startswith("acc_")
        else None
    )
    alert = Alert(
        id=uid("alt"),
        event_id=event.id,
        subject=event.subject,
        transaction_id=event.transaction_id,
        account_id=wallet.id if wallet else None,
        score=score,
        severity=severity(score),
        rules=rules,
        evidence=list(dict.fromkeys(evidence)),
        created_at=event.created_at,
    )
    db.add(alert)
    db.add(
        Event(
            kind="alert_created",
            outcome="flagged",
            actor_id=event.actor_id,
            subject=event.subject,
            resource_id=alert.id,
            transaction_id=event.transaction_id,
            amount_cents=event.amount_cents,
            correlation_id=event.correlation_id,
            created_at=event.created_at,
        )
    )
    db.flush()
