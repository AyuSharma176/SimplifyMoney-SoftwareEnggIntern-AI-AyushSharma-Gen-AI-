"""Read a single customer's event stream from the server's local database."""
import argparse
import os
from pathlib import Path

from .store import encode, trace, transaction


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("user_id")
    args = cli.parse_args()
    path = Path(os.getenv("GOLD_DB", "data/gold.sqlite"))
    if not path.is_file():
        cli.error("No database. Start the server first or set GOLD_DB.")
    with transaction(path, write=False) as db:
        rows = trace(db, args.user_id)
    if not rows:
        cli.error("No events for this user")
    for row in rows:
        print(encode(row))


if __name__ == "__main__":
    main()
