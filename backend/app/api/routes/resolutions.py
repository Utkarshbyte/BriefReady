from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.entities import Requirement, RequirementEvent, Question, RequestVersion
from app.schemas.analysis import RequirementPatch, ReplyIn, QuestionOut, WorkspaceUpdateOut
from app.api.routes.replies import save_reply
from app.services.workspace_sync import sync_briefs, workspace_response

router = APIRouter(prefix="/api", tags=["Requirement resolution"])


@router.patch("/requirements/{requirement_id}", response_model=WorkspaceUpdateOut)
def patch_requirement(requirement_id: str, payload: RequirementPatch, db: Session = Depends(get_db)):
    req = db.query(Requirement).filter(Requirement.id == requirement_id).first()
    if req is None:
        raise HTTPException(404, detail="Requirement not found. Use its database_id, not its REQ display code.")
    # Serialize scope/checklist/brief changes for a version on PostgreSQL.
    db.query(RequestVersion).filter(RequestVersion.id == req.analysis.version_id).with_for_update().one()
    db.refresh(req)
    if not payload.model_fields_set or any(getattr(payload, field) is None for field in payload.model_fields_set if field != "decision_note"):
        raise HTTPException(422, detail="Provide a status, decision note, or checklist completion value.")
    status = payload.status or req.status
    note = ((payload.decision_note or "").strip() or None) if "decision_note" in payload.model_fields_set else req.decision_note
    if status in ("confirmed", "out_of_scope") and (status != req.status or req.decision_note) and not note:
        raise HTTPException(422, detail="Add a decision note explaining the agreed scope before resolving this item.")
    completed = payload.completed if payload.completed is not None else req.completed
    if payload.completed and (status != "confirmed" or req.category not in ("feature", "objective")):
        raise HTTPException(422, detail="Only confirmed deliverables can be marked complete.")
    if status != "confirmed":
        completed = False
    if (req.status, req.decision_note, req.completed) != (status, note, completed):
        db.add(RequirementEvent(requirement=req, previous_status=req.status, status=status, previous_note=req.decision_note,
                                decision_note=note, previous_completed=req.completed, completed=completed))
        if (req.status, req.decision_note) != (status, note):
            req.resolved_at = datetime.now(timezone.utc) if status in ("confirmed", "out_of_scope") else None
        req.status, req.decision_note, req.completed = status, note, completed
    db.flush()
    brief = sync_briefs(db, req.analysis)
    db.commit()
    return workspace_response(db, req.analysis, brief)


@router.patch("/questions/{question_id}", response_model=QuestionOut)
def patch_question(question_id: str, payload: ReplyIn, db: Session = Depends(get_db)):
    question = db.query(Question).filter(Question.id == question_id).first()
    if question is None:
        raise HTTPException(404, detail="Question not found. Use its database_id, not its Q display code.")
    reply = save_reply(question.analysis_id, question.code, payload, db)
    return QuestionOut(id=question.code, database_id=question.id, requirement_id=question.requirement_code,
                       question=question.question, priority=question.priority, reply=reply)
