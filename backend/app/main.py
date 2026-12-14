import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes.auth import router as auth_router
from app.api.routes.comparisons import router as comparisons_router
from app.api.routes.shares import router as shares_router
from app.api.routes.workspace import router as workspace_router
from app.db.database import init_db
from app.models import entities  # noqa: F401 - ensures tables register before create_all

db_init_error = init_db()

app = FastAPI(
    title="BriefReady API",
    version="1.0.0",
    description="Evidence-first project intelligence and scope management backend.",
)

default_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
extra_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*default_origins, *extra_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.include_router(auth_router)
app.include_router(workspace_router)
app.include_router(comparisons_router)
app.include_router(shares_router)


@app.get("/health")
def health_check():
    return {"status": "ok", "db_init_error": db_init_error}
