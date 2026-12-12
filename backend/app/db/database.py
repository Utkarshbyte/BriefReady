import os
from pathlib import Path
from urllib.parse import quote, unquote
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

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


def init_db() -> str | None:
    try:
        Base.metadata.create_all(bind=engine)
        # create_all does not add columns to existing deployments. These additive
        # migrations are compatible with SQLite and PostgreSQL and retain all data.
        additions = {
            "decision_note": "TEXT",
            "completed": "BOOLEAN NOT NULL DEFAULT FALSE",
            "resolved_at": "TIMESTAMP",
        }
        for name, ddl in additions.items():
            if name not in {c["name"] for c in inspect(engine).get_columns("requirements")}:
                try:
                    with engine.begin() as connection:
                        connection.execute(text(f"ALTER TABLE requirements ADD COLUMN {name} {ddl}"))
                except Exception:
                    # Another worker may have added it between inspection and ALTER.
                    if name not in {c["name"] for c in inspect(engine).get_columns("requirements")}:
                        raise
        return None
    except Exception as exc:
        return str(exc)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
