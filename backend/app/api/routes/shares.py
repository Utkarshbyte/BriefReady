import secrets
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.api.routes.auth import get_current_user
from app.db.database import get_db
from app.models.entities import Project, ProjectShare, User
from app.schemas.analysis import (
    BriefOut,
    PublicProjectView,
    PublicVersionView,
    ShareLinkOut,
)
from app.services.analysis_service import build_response_from_db
from app.services.brief_builder import build_markdown_brief
from app.services.brief_exporter import (
    ExportFormat,
    build_export_filename,
    export_brief_docx,
    export_brief_markdown,
    export_brief_pdf,
)
from app.services.scope_comparator import build_comparison_response

router = APIRouter(prefix="/api", tags=["Public Supervisor Share"])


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


def _get_active_share(db: Session, token: str) -> ProjectShare:
    share = (
        db.query(ProjectShare)
        .filter(ProjectShare.token == token, ProjectShare.is_active.is_(True))
        .first()
    )
    if not share or not share.project:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "SHARE_NOT_FOUND",
                    "message": "This share link is invalid or has been revoked.",
                }
            },
        )
    return share


def _to_share_out(project_id: str, share: ProjectShare | None) -> ShareLinkOut:
    if not share or not share.is_active:
        return ShareLinkOut(project_id=project_id, is_active=False, token=None, share_path=None)
    return ShareLinkOut(
        project_id=project_id,
        is_active=True,
        token=share.token,
        share_path=f"/share/{share.token}",
    )


@router.get("/projects/{project_id}/share", response_model=ShareLinkOut)
def get_project_share(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    return _to_share_out(project.id, project.share)


@router.post("/projects/{project_id}/share", response_model=ShareLinkOut)
def enable_project_share(
    project_id: str,
    regenerate: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    share = project.share
    if share is None:
        share = ProjectShare(
            project_id=project.id,
            token=secrets.token_urlsafe(24),
            is_active=True,
        )
        db.add(share)
    else:
        share.is_active = True
        if regenerate or not share.token:
            share.token = secrets.token_urlsafe(24)

    db.commit()
    db.refresh(share)
    return _to_share_out(project.id, share)


@router.delete("/projects/{project_id}/share", response_model=ShareLinkOut)
def revoke_project_share(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = _get_owned_project(db, project_id, current_user.id)
    if project.share is not None:
        project.share.is_active = False
        db.commit()
    return _to_share_out(project.id, project.share)


@router.get("/public/projects/{token}", response_model=PublicProjectView)
def get_public_project_view(
    token: str,
    db: Session = Depends(get_db),
):
    share = _get_active_share(db, token)
    project = share.project
    ordered_versions = sorted(project.versions, key=lambda v: v.version_number)

    version_views: list[PublicVersionView] = []
    for version in ordered_versions:
        latest_analysis = (
            sorted(version.analyses, key=lambda a: a.created_at)[-1]
            if version.analyses
            else None
        )
        analysis_out = (
            build_response_from_db(latest_analysis, project.id)
            if latest_analysis
            else None
        )
        matching_briefs = [b for b in project.briefs if b.version_id == version.id]
        latest_brief = (
            sorted(matching_briefs, key=lambda b: b.updated_at)[-1]
            if matching_briefs
            else None
        )
        brief_out = (
            BriefOut(
                id=latest_brief.id,
                project_id=latest_brief.project_id,
                version_id=latest_brief.version_id,
                content=latest_brief.content,
                version=int(latest_brief.version or 1),
                updated_at=latest_brief.updated_at,
            )
            if latest_brief
            else None
        )
        version_views.append(
            PublicVersionView(
                version_id=version.id,
                version_number=version.version_number,
                original_text=version.original_text,
                created_at=version.created_at,
                analysis=analysis_out,
                brief=brief_out,
            )
        )

    latest_comparison = (
        build_comparison_response(sorted(project.comparisons, key=lambda c: c.created_at)[-1])
        if project.comparisons
        else None
    )

    return PublicProjectView(
        project_id=project.id,
        name=project.name,
        created_at=project.created_at,
        versions=version_views,
        latest_comparison=latest_comparison,
    )


@router.get("/public/projects/{token}/export")
def export_public_project_brief(
    token: str,
    format: ExportFormat = Query(default="pdf"),
    version_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    share = _get_active_share(db, token)
    project = share.project
    if not project.versions:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "VERSION_NOT_FOUND", "message": "No request versions found."}},
        )

    ordered_versions = sorted(project.versions, key=lambda v: v.version_number)
    if version_id:
        version = next((v for v in ordered_versions if v.id == version_id), None)
        if not version:
            raise HTTPException(
                status_code=404,
                detail={"error": {"code": "VERSION_NOT_FOUND", "message": "Request version not found."}},
            )
    else:
        version = ordered_versions[-1]

    if not version.analyses:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "ANALYSIS_REQUIRED",
                    "message": "This version has not been analyzed yet.",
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
