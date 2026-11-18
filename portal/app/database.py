"""
SQLAlchemy engine/session setup.

Kept deliberately thin: nothing elsewhere in the app imports sqlite3 or
assumes a particular backend, so pointing DATABASE_URL at Postgres (and
adding psycopg2 to requirements.txt) is the only change needed to move off
SQLite later.
"""

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config

connect_args = {}
if config.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
    # Make sure the directory for the sqlite file exists.
    if ":memory:" not in config.DATABASE_URL:
        db_path = config.DATABASE_URL.split("///", 1)[-1]
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(config.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
