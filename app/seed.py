"""Development fixtures. No production credentials or real customer data."""

import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from app.audit import record
from app.auth import hasher
from app.config import Settings
from app.db import User, Wallet, connect, now, uid
from app.payments import Deposit, Transfer, posting

DEMO_ID = "usr_11111111111141118111111111111111"
NAMES = ["Operating account", "Treasury reserve", "Vendor payments"]
ACCOUNTS = [
    "acc_103f0a9481bf48179e966d906b4a" + tail for tail in ("4821", "7092", "3158")
]


def seed(db: Session, cfg: Settings, anchor=None):
    if not cfg.demo and not (cfg.hosted and db.info.get("visitor_schema")):
        raise RuntimeError(
            "Seeding is available only in an explicitly enabled development demo"
        )
    actor = uid("usr") if cfg.hosted else DEMO_ID
    accounts = [uid("acc") for _ in NAMES] if cfg.hosted else ACCOUNTS
    if db.get(User, actor):
        return False
    db.info["settings"] = cfg
    base = (anchor or now()).replace(microsecond=0) - timedelta(minutes=10)
    db.add(
        User(
            id=actor,
            username="alex.morgan",
            role="analyst",
            demo=True,
            # The hosted profile exposes no password authentication route.
            password_hash="!" if cfg.hosted else hasher.hash(secrets.token_urlsafe(36)),
            created_at=base - timedelta(days=31),
        )
    )
    db.flush()
    for index, (name, account) in enumerate(zip(NAMES, accounts, strict=True)):
        created = base - timedelta(days=30) + timedelta(seconds=index)
        db.info["request_id"] = uid("req")
        db.add(
            Wallet(
                id=account,
                owner=name,
                user_id=actor,
                created_at=created,
            )
        )
        record(
            db,
            "account_created",
            actor,
            resource=account,
            at=created,
        )
    operating, reserve, vendors = accounts

    def add(days, minutes, target, cents, source=None):
        db.info["request_id"] = uid("req")
        body = {"amount_cents": cents, "destination_id": target}
        request = Transfer(source_id=source, **body) if source else Deposit(**body)
        posting(
            db,
            actor,
            request,
            f"seed-{days}-{minutes}-{target}",
            at=base - timedelta(days=days, minutes=minutes),
        )

    # Fixed scenarios and amounts, with dates relative to the first seed.
    add(29, 0, operating, 3_800_000)
    add(28, 0, reserve, 630_000)
    daily = [
        78500,
        32500,
        192000,
        97100,
        18600,
        108000,
        87000,
        264000,
        124500,
        61200,
        103200,
        37900,
        137600,
        80500,
        58700,
        96000,
        40300,
        143900,
        58000,
        87300,
        61100,
        28000,
        59100,
        62500,
        19500,
        87200,
        41000,
        33100,
    ]
    for days in reversed(range(len(daily))):
        amount = daily[days]
        if days % 3 == 1:
            add(days, 20, vendors, amount, operating)
        elif days % 3 == 2:
            add(days, 20, reserve, amount, operating)
        else:
            add(days, 20, operating, amount)
    add(6, 2, operating, 552300)
    add(3, 2, reserve, 515000, operating)
    for i in range(3):
        db.info["request_id"] = uid("req")
        posting(
            db,
            actor,
            Transfer(
                source_id=operating,
                destination_id=vendors,
                amount_cents=16000 + i * 500,
            ),
            f"seed-burst-{i}",
            at=base - timedelta(days=1) + timedelta(seconds=i * 9),
        )
    add(0, 10, operating, 210000)
    add(0, 0, vendors, 62500, operating)
    return True


if __name__ == "__main__":
    with Session(connect()) as db, db.begin():
        print("Demo created" if seed(db, Settings.load()) else "Demo already seeded")
