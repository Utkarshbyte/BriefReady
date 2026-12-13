import os
from pathlib import Path
from urllib.parse import quote, unquote
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import declarative_base, sessionmaker
from app.core.security import can_decrypt_text, encrypt_text

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _normalize_database_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql") and "://" in url and "@" in url:
        scheme, rest = url.split("://", 1)
        userinfo, hostpart = rest.rsplit("@", 1)
        if ":" in userinfo:
            user, password = userinfo.split(":", 1)
            encoded_pw = quote(unquote(password), safe="")
            url = f"{scheme}://{user}:{encoded_pw}@{hostpart}"
    return url


default_db_url = "sqlite:////tmp/briefready.db" if os.getenv("VERCEL") else "sqlite:///./briefready.db"
DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL", default_db_url))

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

_MIGRATION_ADVISORY_LOCK_ID = 824619371


def _add_column_if_missing(target_engine, table: str, column: str, sqlite_ddl: str, pg_ddl: str) -> None:
    inspector = inspect(target_engine)
    if table not in inspector.get_table_names():
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table)}
    if column in existing_cols:
        return

    is_pg = target_engine.dialect.name == "postgresql"
    stmt = (
        f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {pg_ddl}"
        if is_pg
        else f"ALTER TABLE {table} ADD COLUMN {column} {sqlite_ddl}"
    )
    try:
        with target_engine.begin() as conn:
            conn.execute(text(stmt))
    except (OperationalError, ProgrammingError) as exc:
        msg = str(exc).lower()
        if "duplicate column" in msg or "already exists" in msg:
            return
        raise


def migrate_db(target_engine=None) -> None:
    """Idempotent, non-destructive schema migration for both SQLite and PostgreSQL."""
    eng = target_engine or engine
    is_pg = eng.dialect.name == "postgresql"

    def _apply() -> None:
        _add_column_if_missing(eng, "projects", "user_id", "VARCHAR", "VARCHAR")

        # Requirement resolution and deliverables checklist tracking
        _add_column_if_missing(eng, "requirements", "decision_note", "TEXT", "TEXT")
        _add_column_if_missing(eng, "requirements", "resolved_at", "DATETIME", "TIMESTAMP")
        _add_column_if_missing(
            eng,
            "requirements",
            "manually_confirmed",
            "BOOLEAN NOT NULL DEFAULT 0",
            "BOOLEAN NOT NULL DEFAULT FALSE",
        )
        _add_column_if_missing(
            eng,
            "requirements",
            "deliverable_checked",
            "BOOLEAN NOT NULL DEFAULT 0",
            "BOOLEAN NOT NULL DEFAULT FALSE",
        )

        # Client clarification question answers
        _add_column_if_missing(eng, "questions", "answer", "TEXT", "TEXT")
        _add_column_if_missing(eng, "questions", "answered_at", "DATETIME", "TIMESTAMP")

        # Optimistic concurrency version counter on briefs
        _add_column_if_missing(
            eng,
            "briefs",
            "version",
            "INTEGER NOT NULL DEFAULT 1",
            "INTEGER NOT NULL DEFAULT 1",
        )

        # Encrypt any legacy plaintext rows created before field encryption was enabled.
        tables = set(inspect(eng).get_table_names())
        with eng.begin() as conn:
            if "request_versions" in tables:
                rows = conn.execute(text("SELECT id, original_text FROM request_versions")).fetchall()
                for row_id, raw_text in rows:
                    if raw_text and not raw_text.startswith("gAAAA") and not can_decrypt_text(raw_text):
                        conn.execute(
                            text("UPDATE request_versions SET original_text = :val WHERE id = :id"),
                            {"val": encrypt_text(raw_text), "id": row_id},
                        )
            if "briefs" in tables:
                rows = conn.execute(text("SELECT id, content FROM briefs")).fetchall()
                for row_id, raw_content in rows:
                    if raw_content and not raw_content.startswith("gAAAA") and not can_decrypt_text(raw_content):
                        conn.execute(
                            text("UPDATE briefs SET content = :val WHERE id = :id"),
                            {"val": encrypt_text(raw_content), "id": row_id},
                        )

    if is_pg:
        with eng.begin() as lock_conn:
            lock_conn.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": _MIGRATION_ADVISORY_LOCK_ID},
            )
            _apply()
    else:
        _apply()


def _migrate_legacy_schema() -> None:
    migrate_db(engine)


def init_db() -> str | None:
    try:
        Base.metadata.create_all(bind=engine)
        migrate_db(engine)
        return None
    except Exception as exc:
        return str(exc)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
