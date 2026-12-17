"""Fail closed unless the development-only demo is explicitly enabled."""

import os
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
    provider: str = "demo"

    @classmethod
    def load(cls):
        development = os.getenv("APP_ENV") == "development"
        return cls(
            demo=development and os.getenv("DEMO_MODE") == "true",
            secure_cookie=not development,
            session_minutes=int(os.getenv("SESSION_MINUTES", "60")),
            large_cents=int(os.getenv("LARGE_CENTS", "500000")),
            burst_count=int(os.getenv("BURST_COUNT", "3")),
            denial_count=int(os.getenv("DENIAL_COUNT", "3")),
            window_seconds=int(os.getenv("WINDOW_SECONDS", "60")),
            provider=os.getenv("AI_PROVIDER", "demo"),
        )

    def __post_init__(self):
        if self.provider not in ("demo", "compatible"):
            raise ValueError("Unknown AI_PROVIDER")
        if not (
            1 <= self.session_minutes <= 1440
            and 2 <= self.burst_count <= 6
            and 2 <= self.denial_count <= 6
            and self.large_cents > 0
            and 5 <= self.window_seconds <= 3600
        ):
            raise ValueError("Invalid session or detection settings")
