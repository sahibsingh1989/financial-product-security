"""Migrate and optionally provision a synthetic development workspace before serving."""

import os

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import connect
from app.seed import seed


def main():
    settings = Settings.load()
    if settings.hosted:
        raise RuntimeError(
            "Use python -m scripts.public_demo for the isolated public profile"
        )
    command.upgrade(Config("alembic.ini"), "head")
    if settings.demo:
        with Session(connect()) as db, db.begin():
            seed(db, settings)
    uvicorn.run(
        "app.main:app",
        host=os.getenv("BIND_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
