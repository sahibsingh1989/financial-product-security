"""Persisted records. HTTP request and response types live in models.py."""

import os
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

FUND = "system_funding"
MAX_BALANCE = 9_000_000_000_000


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def now() -> datetime:
    return datetime.now(UTC)


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://localhost/meridian")


def connect():
    url = database_url()
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Use a postgresql+psycopg:// DATABASE_URL")
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


class Base(DeclarativeBase):
    pass


class Stamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Stamped, Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("usr"))
    username: Mapped[str] = mapped_column(String(48), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="customer")
    demo: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        CheckConstraint("role IN ('customer','analyst','admin')", name="user_role"),
    )


class Login(Stamped, Base):
    __tablename__ = "sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Wallet(Stamped, Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("acc"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    owner: Mapped[str] = mapped_column(String(100))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    balance_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    __table_args__ = (
        CheckConstraint("currency = 'USD'", name="usd_only"),
        CheckConstraint(
            f"(id = 'system_funding' AND user_id IS NULL AND balance_cents <= 0) OR (id <> 'system_funding' AND user_id IS NOT NULL AND balance_cents BETWEEN 0 AND {MAX_BALANCE})",
            name="fund_or_customer",
        ),
    )


class Payment(Stamped, Base):
    __tablename__ = "transactions"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("txn"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str]
    source_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    destination_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    key_digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(default="posted")
    __table_args__ = (
        UniqueConstraint("actor_id", "key_digest", name="one_posting_per_key"),
        CheckConstraint("amount_cents BETWEEN 1 AND 100000000", name="payment_amount"),
        CheckConstraint(
            "source_id <> destination_id AND destination_id <> 'system_funding'",
            name="distinct_accounts",
        ),
        CheckConstraint(
            "(kind='deposit' AND source_id='system_funding') OR (kind='transfer' AND source_id<>'system_funding')",
            name="valid_source",
        ),
        CheckConstraint("status = 'posted'", name="posted_only"),
        Index("ix_payment_time", "created_at"),
    )


class Entry(Stamped, Base):
    __tablename__ = "ledger_entries"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("led"))
    transaction_id: Mapped[str] = mapped_column(ForeignKey("transactions.id"))
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    change_cents: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        UniqueConstraint("transaction_id", "account_id", name="one_leg_per_account"),
        CheckConstraint("change_cents <> 0", name="nonzero_entry"),
    )


class Event(Stamped, Base):
    __tablename__ = "security_events"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("evt"))
    correlation_id: Mapped[str] = mapped_column(index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    subject: Mapped[str]
    kind: Mapped[str]
    outcome: Mapped[str]
    resource_id: Mapped[str | None]
    transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("transactions.id"), index=True
    )
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        Index("ix_event_window", "subject", "kind", "created_at"),
        Index("ix_event_time", "created_at"),
    )


class Alert(Stamped, Base):
    __tablename__ = "security_alerts"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("alt"))
    event_id: Mapped[str] = mapped_column(ForeignKey("security_events.id"), unique=True)
    transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("transactions.id"), index=True
    )
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id"))
    subject: Mapped[str] = mapped_column(index=True)
    score: Mapped[int]
    severity: Mapped[str]
    rules: Mapped[list] = mapped_column(JSON)
    evidence: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(default="open")
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 100", name="score_range"),
        CheckConstraint(
            "severity IN ('low','medium','high','critical')", name="severity_level"
        ),
        CheckConstraint(
            "status IN ('open','investigating','resolved')", name="alert_state"
        ),
        Index("ix_alert_time", "created_at"),
    )


class Investigation(Stamped, Base):
    __tablename__ = "investigations"
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: uid("inv"))
    alert_id: Mapped[str] = mapped_column(ForeignKey("security_alerts.id"), index=True)
    analyst_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    provider: Mapped[str]
    model: Mapped[str]
    report: Mapped[dict] = mapped_column(JSON)
