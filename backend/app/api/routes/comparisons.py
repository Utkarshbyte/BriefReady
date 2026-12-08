from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.entities import Project, RequestVersion, ScopeComparison
from app.schemas.analysis import ComparisonCreate, ComparisonResponse
from app.services.scope_comparator import build_comparison_response, run_scope_comparison

router = APIRouter(prefix="/api", tags=["Scope Intelligence"])


@router.post("/projects/{project_id}/comparisons", response_model=ComparisonResponse)
def compare_project_versions(
    project_id: str,
    payload: ComparisonCreate,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )

    if payload.old_version_id == payload.new_version_id:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INVALID_INPUT",
                    "message": "old_version_id and new_version_id must be different versions.",
                }
            },
        )

    old_version = (
        db.query(RequestVersion)
        .filter(
            RequestVersion.id == payload.old_version_id,
            RequestVersion.project_id == project.id,
        )
        .first()
    )
    new_version = (
        db.query(RequestVersion)
        .filter(
            RequestVersion.id == payload.new_version_id,
            RequestVersion.project_id == project.id,
        )
        .first()
    )

    if not old_version or not new_version:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "VERSION_NOT_FOUND",
                    "message": "Both versions must exist and belong to this project.",
                }
            },
        )

    if not old_version.analyses or not new_version.analyses:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "COMPARISON_FAILED",
                    "message": "Both versions must be analyzed before comparing scope.",
                }
            },
        )

    return run_scope_comparison(
        db,
        project=project,
        old_version=old_version,
        new_version=new_version,
        use_llm=payload.use_llm,
    )


@router.get("/projects/{project_id}/comparisons", response_model=list[ComparisonResponse])
def list_project_comparisons(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "PROJECT_NOT_FOUND", "message": "Project not found."}},
        )
    ordered = sorted(project.comparisons, key=lambda c: c.created_at, reverse=True)
    return [build_comparison_response(c) for c in ordered]


@router.get("/comparisons/{comparison_id}", response_model=ComparisonResponse)
def get_comparison(comparison_id: str, db: Session = Depends(get_db)):
    comparison = (
        db.query(ScopeComparison).filter(ScopeComparison.id == comparison_id).first()
    )
    if not comparison:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "COMPARISON_NOT_FOUND",
                    "message": "Scope comparison not found.",
                }
            },
        )
    return build_comparison_response(comparison)
