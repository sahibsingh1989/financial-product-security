"""Keep the local development login separate from the disposable hosted experience."""

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    demo: bool = False
    secure_cookie: bool = True
    session_minutes: int = 60
    large_cents: int = 500000
    burst_count: int = 3
    denial_count: int = 3
    window_seconds: int = 60
    outflow_percent: int = 80
    flag_replays: bool = True
    provider: str = "demo"
    hosted: bool = False
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "testserver")

    @classmethod
    def load(cls):
        development = os.getenv("APP_ENV") == "development"
        hosted = os.getenv("APP_ENV") == "hosted-demo"
        defaults = (
            os.getenv("RENDER_EXTERNAL_HOSTNAME", "")
            if hosted
            else "127.0.0.1,localhost,testserver"
        )
        hosts = tuple(
            h.strip().lower()
            for h in os.getenv("ALLOWED_HOSTS", defaults).split(",")
            if h.strip()
        )
        if hosted and (
            os.getenv("AI_API_KEY")
            or os.getenv("DEMO_MODE", "false") != "false"
            or os.getenv("SECURE_COOKIE", "true") != "true"
        ):
            raise ValueError(
                "Hosted demo requires secure cookies, no shared login and no provider key"
            )
        return cls(
            hosted=hosted,
            allowed_hosts=hosts,
            demo=development and os.getenv("DEMO_MODE") == "true",
            secure_cookie=not development or os.getenv("SECURE_COOKIE") == "true",
            session_minutes=int(os.getenv("SESSION_MINUTES", "20" if hosted else "60")),
            large_cents=int(os.getenv("LARGE_CENTS", "500000")),
            burst_count=int(os.getenv("BURST_COUNT", "3")),
            denial_count=int(os.getenv("DENIAL_COUNT", "3")),
            window_seconds=int(os.getenv("WINDOW_SECONDS", "60")),
            outflow_percent=int(os.getenv("OUTFLOW_PERCENT", "80")),
            flag_replays=os.getenv("FLAG_REPLAYS", "true") == "true",
            provider=os.getenv("AI_PROVIDER", "demo"),
        )

    def __post_init__(self):
        if not self.allowed_hosts or any(
            len(h) > 253
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p)
                for p in h.split(".")
            )
            for h in self.allowed_hosts
        ):
            raise ValueError(
                "ALLOWED_HOSTS requires exact hostnames without protocols, ports or wildcards"
            )
        if self.hosted and (
            self.demo
            or not self.secure_cookie
            or self.provider != "demo"
            or "testserver" in self.allowed_hosts
            or self.session_minutes > 30
        ):
            raise ValueError("Unsafe hosted demo settings")
        if self.provider not in ("demo", "compatible"):
            raise ValueError("Unknown AI_PROVIDER")
        if not (
            1 <= self.session_minutes <= 1440
            and 2 <= self.burst_count <= 6
            and 2 <= self.denial_count <= 6
            and self.large_cents > 0
            and 1 <= self.outflow_percent <= 100
            and 5 <= self.window_seconds <= 3600
        ):
            raise ValueError("Invalid session or detection settings")
