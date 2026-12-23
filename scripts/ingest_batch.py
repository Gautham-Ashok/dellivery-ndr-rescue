"""Explicit one-cycle intake for the development tenant. Commits local records."""

import logging
import sys

from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.db.session import build_engine
from backend.app.services.ingestion import IngestionService
from backend.app.services.workers import Workers


def main():
    if sys.argv[1:] != ["--live"]:
        return 2
    logging.disable(logging.CRITICAL)
    settings = Settings()
    engine = build_engine(settings)
    try:
        workers = Workers(IngestionService(sessionmaker(engine), settings))
        try:
            print("New conversations:", workers.poll())
        finally:
            workers.close()
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Intake incomplete. Earlier commits may remain.")
        sys.exit(1)
