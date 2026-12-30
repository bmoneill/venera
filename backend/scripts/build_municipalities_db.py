"""Command-line utility to (re)seed the municipalities table.

Run with ``python -m backend.scripts.build_municipalities_db`` from the
``venera`` project root to populate the ``municipalities`` table in the
application database from the canonical ``backend/data/municipalities.csv``
source. If the table already has rows, ``--force`` is required, because all
of them (including a GeoNames import) are replaced.
"""

import argparse
import sys

from .. import geodata
from ..database import Base, SessionLocal, engine
from ..models import Municipality


def main(argv: "list[str] | None" = None) -> int:
    """Rebuild the ``municipalities`` table from the CSV source.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code (``0`` on success, ``1`` if the table has rows and
        ``--force`` was not given).
    """
    parser = argparse.ArgumentParser(
        description="Fill the municipalities table from the bundled CSV file."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete all existing municipalities rows first, including a "
        "GeoNames import.",
    )
    args = parser.parse_args(argv)

    Base.metadata.create_all(bind=engine)

    session = SessionLocal()
    try:
        existing = session.query(Municipality).count()
        if existing and not args.force:
            print(
                f"The municipalities table already has {existing:,} rows. "
                "Use --force to delete them and load the bundled CSV file.",
                file=sys.stderr,
            )
            return 1
        # Seeding commits, so the old rows are only gone once the new ones
        # are in place.
        session.query(Municipality).delete()
        count = geodata.seed_municipalities_from_csv(session)
    finally:
        session.close()
    print(f"Wrote {count} municipalities to the application database.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
