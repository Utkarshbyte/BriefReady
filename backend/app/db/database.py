import os
from pathlib import Path
from urllib.parse import quote, unquote
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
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


def _migrate_legacy_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "projects" in tables:
        project_cols = {col["name"] for col in inspector.get_columns("projects")}
        if "user_id" not in project_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE projects ADD COLUMN user_id VARCHAR"))

    # Encrypt any legacy plaintext rows created before field encryption was enabled.
    with engine.begin() as conn:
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


def init_db() -> str | None:
    try:
        Base.metadata.create_all(bind=engine)
        _migrate_legacy_schema()
        return None
    except Exception as exc:
        return str(exc)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
