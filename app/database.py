import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "secret_santa.db")

_raw_db_url = (
    os.environ.get("SECRET_SANTA_DB_URL")
    or os.environ.get("DATABASE_URL")
    or f"sqlite:///{DEFAULT_DB_PATH}"
)
# Normalize Render / Heroku postgres:// URLs for SQLAlchemy 2.0 + psycopg3
if _raw_db_url.startswith("postgres://"):
    DATABASE_URL = _raw_db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif _raw_db_url.startswith("postgresql://"):
    DATABASE_URL = _raw_db_url.replace("postgresql://", "postgresql+psycopg://", 1)
else:
    DATABASE_URL = _raw_db_url

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_columns():
    """Safely adds new registration columns (age, whatsapp) to existing SQLite / Render PostgreSQL tables."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "participants" in tables:
        p_cols = {c["name"] for c in inspector.get_columns("participants")}
        with engine.begin() as conn:
            if "age" not in p_cols:
                conn.execute(text("ALTER TABLE participants ADD COLUMN age INTEGER"))
            if "whatsapp" not in p_cols:
                conn.execute(text("ALTER TABLE participants ADD COLUMN whatsapp VARCHAR(32)"))
    if "groups" in tables:
        g_cols = {c["name"] for c in inspector.get_columns("groups")}
        with engine.begin() as conn:
            if "organiser_age" not in g_cols:
                conn.execute(text("ALTER TABLE groups ADD COLUMN organiser_age INTEGER"))
            if "organiser_whatsapp" not in g_cols:
                conn.execute(text("ALTER TABLE groups ADD COLUMN organiser_whatsapp VARCHAR(32)"))
            if "group_category" not in g_cols:
                conn.execute(text("ALTER TABLE groups ADD COLUMN group_category VARCHAR(32) DEFAULT 'general'"))
            # Update legacy default Christmas Day date to Christmas Eve (24th Evening)
            conn.execute(
                text(
                    "UPDATE groups SET celebration_date = :new_date "
                    "WHERE celebration_date = :old_date"
                ),
                {
                    "new_date": "Thursday, 24 December 2026 (Christmas Eve Evening)",
                    "old_date": "Friday, 25 December 2026",
                },
            )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
