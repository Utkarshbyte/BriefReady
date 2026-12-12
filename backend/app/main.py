from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes.comparisons import router as comparisons_router
from app.api.routes.workspace import router as workspace_router
from app.api.routes.replies import router as replies_router
from app.api.routes.resolutions import router as resolutions_router
from app.db.database import init_db
from app.models import entities  # noqa: F401 — ensures tables register before create_all

db_init_error = init_db()

app = FastAPI(
    title="BriefReady API",
    version="1.0.0",
    description="Evidence-first project intelligence and scope management backend.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(workspace_router)
app.include_router(comparisons_router)
app.include_router(replies_router)
app.include_router(resolutions_router)


@app.get("/health")
def health_check():
    return {"status": "ok", "db_init_error": db_init_error}
