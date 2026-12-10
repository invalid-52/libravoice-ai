"""Database configuration and session management for LibraVoice.

Uses the existing local SQLite file through SQLAlchemy.
"""

import os
import tempfile
from pathlib import Path
from collections.abc import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv(Path(__file__).with_name(".env"))

DEFAULT_DATABASE_URL = "sqlite:///" + Path(__file__).with_name("libravoice.db").as_posix()


def get_database_url() -> str:
    """Select storage explicitly before creating an engine or opening a connection."""
    mode = os.getenv("APP_ENV", "development").strip().lower()
    if mode in {"production", "staging"} and os.environ["APP_ENV"] != mode:
        raise RuntimeError("Use the exact lowercase APP_ENV name for hosted environments.")
    if mode == "test":
        folder = os.getenv("LIBRAVOICE_TEST_DIRECTORY")
        if folder:
            resolved = Path(folder).resolve()
            if resolved.parent == Path(tempfile.gettempdir()).resolve() and resolved.is_dir():
                return "sqlite:///" + (resolved / "library.db").as_posix()
        raise RuntimeError("Tests require a dedicated temporary database directory.")
    if mode in {"production", "staging"}:
        setting = f"LIBRAVOICE_{mode.upper()}_DATABASE_URL"
        try:
            target = make_url(os.environ[setting].replace("postgres://", "postgresql://", 1))
            if target.get_backend_name() != "postgresql" or not target.host or not target.password:
                raise ValueError()
            if mode == "production":
                ref = "sqcecsrcxmjyqdrsgbpm"
                direct = target.host == f"db.{ref}.supabase.co"
                pooled = target.host.endswith(".pooler.supabase.com") and (target.username or "").endswith("."+ref)
                if not (direct or pooled):
                    raise ValueError()
            return target.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
        except Exception:
            raise RuntimeError(f"Configure a valid {setting} for this environment.") from None
    if mode not in {"development", "local", "provisioning"}:
        raise RuntimeError("Unrecognized APP_ENV.")
    url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL).strip() or DEFAULT_DATABASE_URL
    if not url.startswith("sqlite:///") and url != "sqlite://":
        raise RuntimeError("Unsupported database URL.")
    if url.startswith("sqlite:///./"):
        url = "sqlite:///" + (Path(__file__).parent / url[len("sqlite:///./"):]).as_posix()
    return url


DATABASE_URL = get_database_url()
engine_options = {"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {
    "pool_size": 3, "max_overflow": 2, "pool_timeout": 8, "pool_recycle": 300,
    "connect_args": {"options": "-c search_path=libravoice_private", "connect_timeout": 6,
                     "sslmode": "verify-full", "sslrootcert": os.getenv("PGSSLROOTCERT", "system"),
                     "prepare_threshold": None},
}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, hide_parameters=True, **engine_options)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=Session,
)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Provide a scoped database session per FastAPI request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create database tables, upgrade legacy schemas if needed, and seed data."""
    from datetime import datetime, timezone

    import models  # noqa: F401 - registers ORM models with Base.metadata
    from seed import seed_library_data

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    if "books" in existing_tables:
        book_cols = {col["name"] for col in inspector.get_columns("books")}
        if "branch" not in book_cols or "book_copies" not in existing_tables:
            raise RuntimeError("Legacy catalogue schema requires an offline migration. Existing tables were preserved.")

    if "call_sessions" in existing_tables:
        call_cols = {col["name"] for col in inspector.get_columns("call_sessions")}
        if "call_id" not in call_cols or "transcript_entries" in existing_tables:
            raise RuntimeError("Legacy call schema requires an offline migration. Existing tables were preserved.")

    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(bind=engine)
    elif set(Base.metadata.tables) - existing_tables:
        raise RuntimeError("Apply the institutional schema migration before startup.")

    if engine.dialect.name == "sqlite":
        with SessionLocal() as db:
            seed_library_data(db)

    with SessionLocal() as db:

        # Recover any calls left IN_PROGRESS after an unexpected server restart
        stale_calls = (
            db.query(models.CallSession)
            .filter(models.CallSession.status == "IN_PROGRESS")
            .all()
        )
        if stale_calls:
            now = datetime.now(timezone.utc)
            for call in stale_calls:
                started = call.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                call.ended_at = now
                call.duration_seconds = max(0, int((now - started).total_seconds()))
                call.status = "DISCONNECTED"
                call.disconnect_reason = "Server restarted while call was in progress."
            db.commit()


def check_database_health() -> tuple[bool, str]:
    """Verify database connectivity and return (is_healthy, dialect_name)."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, engine.dialect.name
    except Exception:
        return False, engine.dialect.name
