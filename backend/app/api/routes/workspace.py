import os
import time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.ai.provider import GeminiProvider, LLMProviderError
from app.db.database import get_db
from app.models.entities import Analysis, Brief, Project, RequestVersion
from app.schemas.analysis import (
    AnalysisResponse,
    AnalyzeRequestIn,
    BriefGenerateIn,
    BriefOut,
    BriefUpdateIn,
    DeleteOut,
    ProjectCreate,
    ProjectDetailOut,
    ProjectOut,
    QuestionOut,
    VersionCreate,
    VersionOut,
)
from app.services.analysis_service import (
    build_response_from_db,
    regenerate_analysis_questions,
    run_version_analysis,
)
from app.services.brief_builder import build_markdown_brief, merge_workspace_snapshot
from app.services.workspace_sync import sync_briefs

router = APIRouter(prefix="/api", tags=["BriefReady Core"])


@router.post("/projects", response_model=ProjectOut)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=payload.name.strip())
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectOut(id=project.id, name=project.name)


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.created_at.desc()).all()
    return [ProjectOut(id=p.id, name=p.name) for p in projects]


@router.get("/projects/{project_id}", response_model=ProjectDetailOut)
def get_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    ordered_versions = sorted(project.versions, key=lambda v: v.version_number)
    return ProjectDetailOut(
        id=project.id,
        name=project.name,
        created_at=project.created_at,
        versions=[
            VersionOut(
                id=v.id,
                project_id=v.project_id,
                version_number=v.version_number,
                original_text=v.original_text,
            )
            for v in ordered_versions
        ],
    )


@router.delete("/projects/{project_id}", response_model=DeleteOut)
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    db.delete(project)
    db.commit()
    return DeleteOut(deleted=True, id=project_id)


@router.get("/projects/{project_id}/versions", response_model=list[VersionOut])
def list_versions(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    ordered_versions = sorted(project.versions, key=lambda v: v.version_number)
    return [
        VersionOut(
            id=v.id,
            project_id=v.project_id,
            version_number=v.version_number,
            original_text=v.original_text,
        )
        for v in ordered_versions
    ]


@router.post("/projects/{project_id}/versions", response_model=VersionOut)
def create_version(
    project_id: str, payload: VersionCreate, db: Session = Depends(get_db)
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )

    next_num = len(project.versions) + 1
    version = RequestVersion(
        project_id=project.id,
        version_number=next_num,
        original_text=payload.original_text,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return VersionOut(
        id=version.id,
        project_id=version.project_id,
        version_number=version.version_number,
        original_text=version.original_text,
    )


@router.post("/versions/{version_id}/analyze", response_model=AnalysisResponse)
def analyze_version(
    version_id: str,
    payload: AnalyzeRequestIn = AnalyzeRequestIn(),
    db: Session = Depends(get_db),
):
    version = db.query(RequestVersion).filter(RequestVersion.id == version_id).first()
    if not version:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "VERSION_NOT_FOUND", "message": "Request version not found."}},
        )

    try:
        return run_version_analysis(
            db, version, force_reanalysis=payload.force_reanalysis
        )
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "ANALYSIS_FAILED", "message": str(exc)}},
        ) from exc


@router.get("/versions/{version_id}/analysis", response_model=AnalysisResponse)
def get_latest_analysis(version_id: str, db: Session = Depends(get_db)):
    version = db.query(RequestVersion).filter(RequestVersion.id == version_id).first()
    if not version or not version.analyses:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "VERSION_NOT_FOUND", "message": "No analysis found for this version."}},
        )
    latest = sorted(version.analyses, key=lambda a: a.created_at)[-1]
    return build_response_from_db(latest, version.project_id)


@router.post("/analyses/{analysis_id}/questions", response_model=list[QuestionOut])
def generate_clarification_questions(analysis_id: str, db: Session = Depends(get_db)):
    analysis = db.query(Analysis).filter(Analysis.id == analysis_id).first()
    if not analysis:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."}},
        )
    if any(q.reply for q in analysis.questions):
        raise HTTPException(409, detail={"error": {"code": "QUESTIONS_HAVE_REPLIES", "message": "These questions have saved client replies. Add a request revision to generate new questions without losing them."}})
    try:
        questions = regenerate_analysis_questions(db, analysis)
        sync_briefs(db, analysis)
        db.commit()
        return questions
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "ANALYSIS_FAILED", "message": str(exc)}},
        ) from exc


@router.post("/projects/{project_id}/brief", response_model=BriefOut)
def generate_project_brief(
    project_id: str,
    payload: BriefGenerateIn = BriefGenerateIn(),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )

    if payload.version_id:
        version = (
            db.query(RequestVersion)
            .filter(RequestVersion.id == payload.version_id, RequestVersion.project_id == project.id)
            .first()
        )
    else:
        ordered = sorted(project.versions, key=lambda v: v.version_number)
        version = ordered[-1] if ordered else None

    if not version or not version.analyses:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "VERSION_NOT_FOUND",
                    "message": "No analyzed request version found for this project.",
                }
            },
        )

    latest_analysis = sorted(version.analyses, key=lambda a: a.created_at)[-1]
    analysis_response = build_response_from_db(latest_analysis, project.id)
    content = build_markdown_brief(project.name, version.version_number, analysis_response)

    brief = Brief(project_id=project.id, version_id=version.id, content=content)
    db.add(brief)
    db.commit()
    db.refresh(brief)
    return BriefOut(
        id=brief.id,
        project_id=brief.project_id,
        version_id=brief.version_id,
        content=brief.content,
        updated_at=brief.updated_at,
    )


@router.get("/projects/{project_id}/brief", response_model=BriefOut)
def get_latest_project_brief(project_id: str, version_id: str | None = None, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    candidates = [b for b in project.briefs if version_id is None or b.version_id == version_id]
    if not candidates:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "BRIEF_NOT_FOUND", "message": "No brief generated for this project yet."}},
        )
    latest_brief = sorted(candidates, key=lambda b: b.updated_at)[-1]
    return BriefOut(
        id=latest_brief.id,
        project_id=latest_brief.project_id,
        version_id=latest_brief.version_id,
        content=latest_brief.content,
        updated_at=latest_brief.updated_at,
    )


@router.patch("/briefs/{brief_id}", response_model=BriefOut)
def update_brief(brief_id: str, payload: BriefUpdateIn, db: Session = Depends(get_db)):
    brief = db.query(Brief).filter(Brief.id == brief_id).first()
    if not brief:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "BRIEF_NOT_FOUND", "message": "Brief not found."}},
        )
    version = db.query(RequestVersion).filter(RequestVersion.id == brief.version_id).with_for_update().first() if brief.version_id else None
    if version and version.analyses:
        latest = max(version.analyses, key=lambda a: a.created_at)
        generated = build_markdown_brief(version.project.name, version.version_number, build_response_from_db(latest, version.project_id))
        brief.content = merge_workspace_snapshot(payload.content, generated)
    else:
        brief.content = payload.content
    db.commit()
    db.refresh(brief)
    return BriefOut(
        id=brief.id,
        project_id=brief.project_id,
        version_id=brief.version_id,
        content=brief.content,
        updated_at=brief.updated_at,
    )


class _GeminiPing(BaseModel):
    ok: bool
    reply: str


@router.get("/diagnostics")
def get_diagnostics(db: Session = Depends(get_db)):
    db_ok = False
    db_error = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_error = str(exc)

    api_key = os.getenv("GEMINI_API_KEY", "")
    key_configured = bool(
        api_key and api_key not in ("paste_your_actual_key_here", "your_gemini_api_key_here", "your_actual_gemini_api_key")
    )
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
    fallback_models = [
        m.strip()
        for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-2.5-flash,gemini-4-hydrogen").split(",")
        if m.strip()
    ]

    return {
        "backend": "ok",
        "database": {
            "ok": db_ok,
            "dialect": db.bind.dialect.name if db.bind else "unknown",
            "error": db_error,
        },
        "gemini": {
            "configured": key_configured,
            "model": model,
            "fallback_models": fallback_models,
        },
    }


@router.post("/diagnostics/gemini")
def test_gemini_connection():
    started = time.perf_counter()
    try:
        provider = GeminiProvider()
        result = provider._generate_structured(
            system_instruction="You are a health check responder. Return ok=true and reply='pong'.",
            user_content="ping",
            schema_cls=_GeminiPing,
        )
        latency_ms = round((time.perf_counter() - started) * 1000)
        return {
            "ok": True,
            "model": provider.last_used_model,
            "latency_ms": latency_ms,
            "reply": result.reply,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "model": os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"),
            "latency_ms": latency_ms,
            "error": str(exc),
        }
