"""Create local Compose settings once, without exposing credentials in the terminal."""

import os
import secrets
from pathlib import Path


def configure(root: Path):
    template = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("POSTGRES_PASSWORD", "MERIDIAN_PASSWORD"):
        template = template.replace(f"{key}=\n", f"{key}={secrets.token_hex(32)}\n")
    try:
        fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("Existing .env preserved. Check its settings before starting Compose.")
        return
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write(template)
    print("Local demo settings created in .env. Keep this file private.")


if __name__ == "__main__":
    configure(Path(__file__).resolve().parents[1])
