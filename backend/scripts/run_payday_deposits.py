"""Run automatic payday deposits for all due users.

Usage:
    python -m scripts.run_payday_deposits
    python -m scripts.run_payday_deposits --date 2026-12-25
"""

from __future__ import annotations

import argparse
from datetime import date

from app.core.db import SessionLocal
from app.services.payday import run_payday_deposits


def main() -> None:
    parser = argparse.ArgumentParser(description="Run automatic monthly payday deposits.")
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="Override target date (YYYY-MM-DD). Defaults to today.",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        created = run_payday_deposits(db, today=args.date)
        print(f"Processed payday deposits: {len(created)} user(s) credited.")


if __name__ == "__main__":
    main()
