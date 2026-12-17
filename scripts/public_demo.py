"""Run a single disposable demo. Never connect this launcher to a customer database."""

import os
import secrets
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
import uvicorn
from psycopg import sql
from sqlalchemy.engine import URL

from app.config import Settings


@contextmanager
def temporary_database():
    # The bootstrap credential exists only in this process and a private initdb file.
    with TemporaryDirectory(prefix="meridian-") as directory:
        root = Path(directory)
        data = root / "data"
        password_file = root / "bootstrap"
        admin = secrets.token_hex(32)
        password_file.write_text(admin + "\n", encoding="ascii")
        subprocess.run(
            [
                "initdb",
                "-D",
                data,
                "-U",
                "bootstrap",
                "--no-locale",
                "-E",
                "UTF8",
                "--auth=scram-sha-256",
                "--pwfile",
                password_file,
                "--no-instructions",
            ],
            check=True,
        )
        password_file.unlink()
        port = int(os.getenv("DEMO_DB_PORT", "5432"))
        options = f"-h 127.0.0.1 -p {port} -c shared_buffers=24MB -c max_connections=24 -c jit=off"
        if os.name != "nt":
            with (data / "postgresql.conf").open("a", encoding="utf-8") as config:
                config.write("\nunix_socket_directories = ''\n")
        control = ["pg_ctl", "-D", data, "-w", "-t", "40"]
        subprocess.run(
            [*control, "-l", root / "postgres.log", "-o", options, "start"], check=True
        )
        try:
            password = secrets.token_hex(32)
            with psycopg.connect(
                host="127.0.0.1",
                port=port,
                dbname="postgres",
                user="bootstrap",
                password=admin,
                autocommit=True,
                connect_timeout=4,
            ) as db:
                db.execute(
                    sql.SQL(
                        "CREATE ROLE visitor_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
                    ).format(sql.Literal(password))
                )
                db.execute("CREATE DATABASE demo OWNER visitor_app")
            yield URL.create(
                "postgresql+psycopg",
                username="visitor_app",
                password=password,
                host="127.0.0.1",
                port=port,
                database="demo",
            ).render_as_string(hide_password=False)
        finally:
            subprocess.run([*control, "stop", "-m", "fast"], check=True)


def main():
    settings = Settings.load()
    if not settings.hosted:
        raise RuntimeError("This entry point requires APP_ENV=hosted-demo")
    if not Path("frontend/dist/index.html").is_file():
        raise RuntimeError("Build the dashboard before starting the public demo")
    if os.getenv("DATABASE_URL") or os.getenv("TEST_DATABASE_URL"):
        raise RuntimeError("The hosted demo provisions its own temporary database")
    with temporary_database() as url:
        os.environ["DATABASE_URL"] = url
        uvicorn.run(
            "app.main:app",
            host=os.getenv("BIND_HOST", "127.0.0.1"),
            port=int(os.getenv("PORT", "8000")),
            workers=1,
            proxy_headers=False,
            access_log=False,
            server_header=False,
            limit_concurrency=32,
            timeout_keep_alive=5,
            ssl_keyfile=os.getenv("DEMO_TLS_KEY_FILE"),
            ssl_certfile=os.getenv("DEMO_TLS_CERT_FILE"),
        )


if __name__ == "__main__":
    main()
