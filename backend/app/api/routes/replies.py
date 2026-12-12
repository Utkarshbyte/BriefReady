from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.provider import GeminiProvider, LLMProviderError
from app.db.database import get_db
from app.models.entities import Question, QuestionReply, RequestVersion
from app.schemas.analysis import ReplyIn, ReplyOut
from app.services.workspace_sync import sync_briefs

router = APIRouter(prefix="/api/analyses", tags=["Client replies"])


def get_question(db: Session, analysis_id: str, question_code: str) -> Question:
    question = db.query(Question).filter(Question.analysis_id == analysis_id, Question.code == question_code).first()
    if question is None:
        raise HTTPException(404, detail={"error": {"code": "QUESTION_NOT_FOUND", "message": "Question not found in this analysis."}})
    return question


def reply_out(reply: QuestionReply) -> ReplyOut:
    return ReplyOut.model_validate(reply, from_attributes=True)


@router.get("/{analysis_id}/questions/{question_code}/reply", response_model=ReplyOut | None)
def get_reply(analysis_id: str, question_code: str, db: Session = Depends(get_db)):
    question = get_question(db, analysis_id, question_code)
    return reply_out(question.reply) if question.reply else None


@router.put("/{analysis_id}/questions/{question_code}/reply", response_model=ReplyOut)
def save_reply(analysis_id: str, question_code: str, payload: ReplyIn, db: Session = Depends(get_db)):
    question = get_question(db, analysis_id, question_code)
    db.query(RequestVersion).filter(RequestVersion.id == question.analysis.version_id).with_for_update().one()
    if not payload.content.strip():
        raise HTTPException(422, detail={"error": {"code": "EMPTY_REPLY", "message": "Paste a client reply first."}})
    reply = question.reply
    if reply is None:
        reply = QuestionReply(question=question, content=payload.content, status="unchecked")
        db.add(reply)
    elif reply.content != payload.content:
        reply.content = payload.content
        reply.status = "unchecked"
        reply.explanation = reply.source_quote = reply.follow_up = reply.model_name = reply.checked_at = None
    db.flush()
    sync_briefs(db, question.analysis)
    db.commit()
    db.refresh(reply)
    return reply_out(reply)


@router.post("/{analysis_id}/questions/{question_code}/reply/check", response_model=ReplyOut)
def check_reply(analysis_id: str, question_code: str, payload: ReplyIn, db: Session = Depends(get_db)):
    # Persist before calling Gemini, so a failed or timed-out check never loses the reply.
    save_reply(analysis_id, question_code, payload, db)
    question = get_question(db, analysis_id, question_code)
    reply = question.reply
    content = reply.content
    requirement = next((r for r in question.analysis.requirements if r.code == question.requirement_code), None)
    try:
        provider = GeminiProvider()
        result = provider.assess_reply({
            "question": question.question,
            "requirement": {"title": requirement.title, "status": requirement.status, "reason": requirement.reason} if requirement else None,
            "original_request": question.analysis.version.original_text,
            "client_reply": content,
        })
    except LLMProviderError as exc:
        raise HTTPException(502, detail={"error": {"code": "REPLY_CHECK_FAILED", "message": "Gemini could not check this reply. Your reply is saved; try again."}}) from exc

    # Do not apply a late response to text another tab has since edited.
    db.query(RequestVersion).filter(RequestVersion.id == question.analysis.version_id).with_for_update().one()
    db.refresh(reply)
    if reply.content != content:
        raise HTTPException(409, detail={"error": {"code": "REPLY_CHANGED", "message": "The reply changed during checking. Check the latest reply again."}})
    quote = (result.source_quote or "").strip()
    supported = bool(quote and quote in content)
    values = {
        "status": result.status,
        "explanation": result.explanation,
        "source_quote": quote if supported else None,
        "follow_up": result.follow_up,
        "model_name": provider.last_used_model,
        "checked_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    if result.status != "unanswered" and not supported:
        values["status"] = "unanswered"
        values["explanation"] = "The assessment did not contain verifiable reply evidence. Review the reply and try again."
        values["follow_up"] = question.question
    elif result.status == "answered":
        values["follow_up"] = None
    elif not values["follow_up"]:
        values["follow_up"] = question.question
    changed = db.query(QuestionReply).filter(QuestionReply.id == reply.id, QuestionReply.content == content).update(values, synchronize_session=False)
    if not changed:
        db.rollback()
        raise HTTPException(409, detail={"error": {"code": "REPLY_CHANGED", "message": "The reply changed during checking. Check the latest reply again."}})
    db.expire(reply)
    sync_briefs(db, question.analysis)
    db.commit()
    db.refresh(reply)
    return reply_out(reply)
