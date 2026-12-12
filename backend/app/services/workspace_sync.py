from datetime import timezone
from sqlalchemy.orm import Session
from app.models.entities import Analysis, Brief
from app.schemas.analysis import BriefOut, WorkspaceUpdateOut
from app.services.analysis_service import build_response_from_db
from app.services.brief_builder import build_markdown_brief, merge_workspace_snapshot


def sync_briefs(db: Session, analysis: Analysis) -> Brief:
    """Persist the live scope snapshot in all drafts for this version, transactionally."""
    version = analysis.version
    snapshot = build_markdown_brief(version.project.name, version.version_number, build_response_from_db(analysis, version.project_id))
    briefs = db.query(Brief).filter(Brief.project_id == version.project_id, Brief.version_id == version.id).all()
    if not briefs:
        row = Brief(project_id=version.project_id, version_id=version.id, content=snapshot)
        db.add(row)
        db.flush()
        return row
    for row in briefs:
        row.content = merge_workspace_snapshot(row.content, snapshot)
    db.flush()
    return max(briefs, key=lambda b: b.updated_at.replace(tzinfo=timezone.utc).timestamp())


def workspace_response(db: Session, analysis: Analysis, brief: Brief) -> WorkspaceUpdateOut:
    db.refresh(brief)
    return WorkspaceUpdateOut(
        analysis=build_response_from_db(analysis, analysis.version.project_id),
        brief=BriefOut.model_validate(brief, from_attributes=True),
    )
