"""Fail CI on unreviewed detect-secrets matches in tracked files, without logging values."""

import json
import subprocess
import sys


def main():
    scan = subprocess.run(
        [sys.executable, "-m", "detect_secrets", "scan", "--no-verify"],
        check=True,
        capture_output=True,
        text=True,
    )
    results = json.loads(scan.stdout)["results"]
    for path, matches in results.items():
        for hit in matches:
            print(f"{path} line {hit['line_number']} - {hit['type']}")
    if results:
        raise SystemExit("Review the flagged files before committing.")
    print("No unreviewed secret patterns in tracked files.")


if __name__ == "__main__":
    main()
