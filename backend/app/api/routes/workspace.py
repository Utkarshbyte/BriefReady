import os
import time
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.ai.provider import (
    DEFAULT_GEMINI_FALLBACK_MODELS,
    DEFAULT_GEMINI_MODEL,
    GeminiProvider,
    LLMProviderError,
)
from sqlalchemy.orm.exc import StaleDataError
from app.api.routes.auth import get_current_user
from app.db.database import get_db
from app.models.entities import (
    Analysis,
    Brief,
    Project,
    Question,
    RequestVersion,
    Requirement,
    User,
)
from app.schemas.analysis import (
    AnalysisResponse,
    AnalyzeRequestIn,
    BriefGenerateIn,
    BriefOut,
    BriefUpdateIn,
    DeleteOut,
    ParsedDocumentOut,
    ProjectCreate,
    ProjectDetailOut,
    ProjectOut,
    QuestionAnswerOut,
    QuestionOut,
    QuestionUpdateIn,
    RequirementResolutionOut,
    RequirementUpdateIn,
    VersionCreate,
    VersionOut,
)
from app.services.analysis_service import (
    ResolutionError,
    build_response_from_db,
    regenerate_analysis_questions,
    run_version_analysis,
    update_question_answer,
    update_requirement_resolution,
)
from app.services.brief_builder import build_markdown_brief
from app.services.brief_exporter import (
    ExportFormat,
    build_export_filename,
    export_brief_docx,
    export_brief_markdown,
    export_brief_pdf,
)
from app.services.document_parser import DocumentParseError, extract_text_from_upload

router = APIRouter(prefix="/api", tags=["BriefReady Core"])


def _get_owned_project(db: Session, project_id: str, user_id: str) -> Project:
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.user_id == user_id)
        .first()
    )
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    return project


def _get_owned_version(db: Session, version_id: str, user_id: str) -> RequestVersion:
    version = (
        db.query(RequestVersion)
        .join(Project, RequestVersion.project_id == Project.id)
        .filter(RequestVersion.id == version_id, Project.user_id == user_id)
        .first()
    )
    if not version:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "VERSION_NOT_FOUND", "message": "Request version not found."}},
        )
    return version


def _get_owned_analysis(db: Session, analysis_id: str, user_id: str) -> Analysis:
    analysis = (
        db.query(Analysis)
        .join(RequestVersion, Analysis.version_id == RequestVersion.id)
        .join(Project, RequestVersion.project_id == Project.id)
        .filter(Analysis.id == analysis_id, Project.user_id == user_id)
        .first()
    )
    if not analysis:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."}},
        )
    return analysis


def _get_owned_brief(db: Session, brief_id: str, user_id: str) -> Brief:
    brief = (
        db.query(Brief)
        .join(Project, Brief.project_id == Project.id)
        .filter(Brief.id == brief_id, Project.user_id == user_id)
        .first()
    )
    if not brief:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "BRIEF_NOT_FOUND", "message": "Brief not found."}},
        )
    return brief


def _get_owned_requirement(db: Session, requirement_id: str, user_id: str) -> Requirement:
    requirement = (
        db.query(Requirement)
        .join(Analysis, Requirement.analysis_id == Analysis.id)
        .join(RequestVersion, Analysis.version_id == RequestVersion.id)
        .join(Project, RequestVersion.project_id == Project.id)
        .filter(Requirement.id == requirement_id, Project.user_id == user_id)
        .first()
    )
    if not requirement:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "REQUIREMENT_NOT_FOUND", "message": "Requirement not found."}},
        )
    return requirement


def _get_owned_question(db: Session, question_id: str, user_id: str) -> Question:
    question = (
        db.query(Question)
        .join(Analysis, Question.analysis_id == Analysis.id)
        .join(RequestVersion, Analysis.version_id == RequestVersion.id)
        .join(Project, RequestVersion.project_id == Project.id)
        .filter(Question.id == question_id, Project.user_id == user_id)
        .first()
    )
    if not question:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "QUESTION_NOT_FOUND", "message": "Question not found."}},
        )
    return question


@router.post("/projects", response_model=ProjectOut)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = Project(name=payload.name.strip(), user_id=current_user.id)
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectOut(id=project.id, name=project.name)


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    projects = (
        db.query(Project)
        .filter(Project.user_id == current_user.id)
        .order_by(Project.created_at.desc())
        .all()
    )
    return [ProjectOut(id=p.id, name=p.name) for p in projects]


@router.get("/projects/{project_id}", response_model=ProjectDetailOut)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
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
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    db.delete(project)
    db.commit()
    return DeleteOut(deleted=True, id=project_id)


@router.get("/projects/{project_id}/versions", response_model=list[VersionOut])
def list_versions(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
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
    project_id: str,
    payload: VersionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)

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


@router.post("/documents/parse", response_model=ParsedDocumentOut)
async def parse_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    try:
        extracted_text, file_type = extract_text_from_upload(file.filename, content)
    except DocumentParseError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc

    return ParsedDocumentOut(
        filename=file.filename or f"document.{file_type}",
        file_type=file_type,  # type: ignore[arg-type]
        char_count=len(extracted_text),
        extracted_text=extracted_text,
    )


@router.post("/projects/{project_id}/versions/upload", response_model=VersionOut)
async def upload_version_document(
    project_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    content = await file.read()
    try:
        extracted_text, _ = extract_text_from_upload(file.filename, content)
    except DocumentParseError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc

    next_num = (max((v.version_number for v in project.versions), default=0)) + 1
    version = RequestVersion(
        project_id=project.id,
        version_number=next_num,
        original_text=extracted_text,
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
    current_user: User = Depends(get_current_user),
):
    version = _get_owned_version(db, version_id, current_user.id)

    try:
        return run_version_analysis(
            db,
            version,
            force_reanalysis=payload.force_reanalysis,
            confirm_reset=payload.confirm_reset,
        )
    except ResolutionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "ANALYSIS_FAILED", "message": str(exc)}},
        ) from exc


@router.get("/versions/{version_id}/analysis", response_model=AnalysisResponse)
def get_latest_analysis(
    version_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    version = _get_owned_version(db, version_id, current_user.id)
    if not version.analyses:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "VERSION_NOT_FOUND", "message": "No analysis found for this version."}},
        )
    latest = sorted(version.analyses, key=lambda a: a.created_at)[-1]
    return build_response_from_db(latest, version.project_id)


@router.post("/analyses/{analysis_id}/questions", response_model=list[QuestionOut])
def generate_clarification_questions(
    analysis_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    analysis = _get_owned_analysis(db, analysis_id, current_user.id)
    try:
        return regenerate_analysis_questions(db, analysis)
    except ResolutionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "ANALYSIS_FAILED", "message": str(exc)}},
        ) from exc


def _brief_conflict(db: Session) -> HTTPException:
    db.rollback()
    return HTTPException(
        status_code=409,
        detail={"error": {"code": "BRIEF_CONFLICT", "message": "Brief changed. Refresh before retrying."}},
    )


@router.patch("/requirements/{requirement_id}", response_model=RequirementResolutionOut)
def patch_requirement(
    requirement_id: str,
    payload: RequirementUpdateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    requirement = _get_owned_requirement(db, requirement_id, current_user.id)
    try:
        return update_requirement_resolution(db, requirement, payload)
    except StaleDataError as exc:
        raise _brief_conflict(db) from exc
    except ResolutionError as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc


@router.patch("/questions/{question_id}", response_model=QuestionAnswerOut)
def patch_question(
    question_id: str,
    payload: QuestionUpdateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    question = _get_owned_question(db, question_id, current_user.id)
    try:
        return update_question_answer(db, question, payload)
    except StaleDataError as exc:
        raise _brief_conflict(db) from exc
    except ResolutionError as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": {"code": exc.code, "message": exc.message}},
        ) from exc


@router.post("/projects/{project_id}/brief", response_model=BriefOut)
def generate_project_brief(
    project_id: str,
    payload: BriefGenerateIn = BriefGenerateIn(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)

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
        version=int(brief.version or 1),
        updated_at=brief.updated_at,
    )


@router.get("/projects/{project_id}/export")
def export_project_brief(
    project_id: str,
    format: ExportFormat = Query("pdf"),
    version_id: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)

    if version_id:
        version = (
            db.query(RequestVersion)
            .filter(RequestVersion.id == version_id, RequestVersion.project_id == project.id)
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

    matching_briefs = [b for b in project.briefs if b.version_id == version.id]
    if matching_briefs:
        brief_content = sorted(matching_briefs, key=lambda b: b.updated_at)[-1].content
    else:
        brief_content = build_markdown_brief(project.name, version.version_number, analysis_response)

    display_title = analysis_response.project_name or project.name
    filename = build_export_filename(display_title, version.version_number, format)

    if format == "pdf":
        payload = export_brief_pdf(project.name, version.version_number, analysis_response, brief_content)
        media_type = "application/pdf"
    elif format == "docx":
        payload = export_brief_docx(project.name, version.version_number, analysis_response, brief_content)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        payload = export_brief_markdown(project.name, version.version_number, analysis_response, brief_content)
        media_type = "text/markdown; charset=utf-8"

    return Response(
        content=payload,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/projects/{project_id}/brief", response_model=BriefOut)
def get_latest_project_brief(
    project_id: str,
    version_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    matching = [b for b in project.briefs if version_id is None or b.version_id == version_id]
    if not matching:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "BRIEF_NOT_FOUND", "message": "No brief generated for this project yet."}},
        )
    latest_brief = sorted(matching, key=lambda b: (b.updated_at, b.id))[-1]
    return BriefOut(
        id=latest_brief.id,
        project_id=latest_brief.project_id,
        version_id=latest_brief.version_id,
        content=latest_brief.content,
        version=int(latest_brief.version or 1),
        updated_at=latest_brief.updated_at,
    )


@router.patch("/briefs/{brief_id}", response_model=BriefOut)
def update_brief(
    brief_id: str,
    payload: BriefUpdateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    brief = _get_owned_brief(db, brief_id, current_user.id)
    current_version = int(brief.version or 1)
    if payload.expected_version is not None and current_version != payload.expected_version:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "BRIEF_CONFLICT",
                    "message": "This brief was updated elsewhere. Refresh to load the latest version before saving.",
                }
            },
        )
    if payload.expected_updated_at is not None and brief.updated_at is not None:
        exp_ts = payload.expected_updated_at.replace(tzinfo=None)
        cur_ts = brief.updated_at.replace(tzinfo=None)
        if abs((cur_ts - exp_ts).total_seconds()) > 0.001:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": {
                        "code": "BRIEF_CONFLICT",
                        "message": "This brief was updated elsewhere. Refresh to load the latest version before saving.",
                    }
                },
            )

    brief.content = payload.content
    brief.version = current_version + 1
    try:
        db.commit()
    except StaleDataError as exc:
        raise _brief_conflict(db) from exc
    db.refresh(brief)
    return BriefOut(
        id=brief.id,
        project_id=brief.project_id,
        version_id=brief.version_id,
        content=brief.content,
        version=int(brief.version or 1),
        updated_at=brief.updated_at,
    )


@router.get("/projects/{project_id}/export")
def export_project_brief(
    project_id: str,
    format: ExportFormat = Query("pdf"),
    version_id: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)

    if version_id:
        version = (
            db.query(RequestVersion)
            .filter(RequestVersion.id == version_id, RequestVersion.project_id == project.id)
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

    matching_briefs = [b for b in project.briefs if b.version_id == version.id]
    if matching_briefs:
        brief_content = sorted(matching_briefs, key=lambda b: b.updated_at)[-1].content
    else:
        brief_content = build_markdown_brief(project.name, version.version_number, analysis_response)

    display_title = analysis_response.project_name or project.name
    filename = build_export_filename(display_title, version.version_number, format)

    if format == "pdf":
        payload = export_brief_pdf(project.name, version.version_number, analysis_response, brief_content)
        media_type = "application/pdf"
    elif format == "docx":
        payload = export_brief_docx(project.name, version.version_number, analysis_response, brief_content)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        payload = export_brief_markdown(project.name, version.version_number, analysis_response, brief_content)
        media_type = "text/markdown; charset=utf-8"

    return Response(
        content=payload,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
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
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    fallback_models = [
        m.strip()
        for m in os.getenv("GEMINI_FALLBACK_MODELS", DEFAULT_GEMINI_FALLBACK_MODELS).split(",")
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
def test_gemini_connection(current_user: User = Depends(get_current_user)):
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
            "model": os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
            "latency_ms": latency_ms,
            "error": str(exc),
        }