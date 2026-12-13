import json
import re
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.ai.provider import GeminiProvider
from app.models.entities import Analysis, Brief, Question, RequestVersion, Requirement
from app.schemas.analysis import (
    AnalysisResponse,
    AnalysisSummary,
    BriefOut,
    EvidenceSpan,
    ProjectReadiness,
    QuestionAnswerOut,
    QuestionOut,
    QuestionUpdateIn,
    RequirementOut,
    RequirementResolutionOut,
    RequirementUpdateIn,
)
from app.services.brief_builder import sync_brief_with_analysis
from app.services.evidence_validator import validate_requirement_evidence

ELIGIBLE_DELIVERABLE_CATEGORIES = frozenset({"feature", "objective"})


class ResolutionError(Exception):
    """Domain error mapped to HTTP status codes in routes."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _code_sort_key(code: str) -> tuple[str, int, str]:
    match = re.match(r"^([A-Za-z-]+?)(\d+)$", code or "")
    if match:
        return (match.group(1), int(match.group(2)), code)
    return (code or "", 0, code or "")


def _extract_code_number(code: str) -> int:
    match = re.search(r"(\d+)$", code or "")
    return int(match.group(1)) if match else 0


def is_deliverable_eligible(status: str, category: str) -> bool:
    return status == "confirmed" and category in ELIGIBLE_DELIVERABLE_CATEGORIES


def compute_summary(reqs: list[RequirementOut]) -> AnalysisSummary:
    confirmed = sum(1 for r in reqs if r.status == "confirmed")
    unclear = sum(1 for r in reqs if r.status == "unclear")
    missing = sum(1 for r in reqs if r.status == "missing")
    out_of_scope = sum(1 for r in reqs if r.status == "out_of_scope")
    unverified_quotes = sum(
        1 for r in reqs if r.status not in ("missing", "out_of_scope") and not r.evidence_verified
    )
    return AnalysisSummary(
        confirmed=confirmed,
        unclear=unclear,
        missing=missing,
        out_of_scope=out_of_scope,
        unverified_quotes=unverified_quotes,
    )


def compute_readiness(reqs: list[RequirementOut]) -> ProjectReadiness:
    if not reqs:
        return "draft"
    if any(r.status in ("unclear", "missing") for r in reqs):
        return "review"
    return "ready"


def _requirement_to_out(r: Requirement) -> RequirementOut:
    spans_data = json.loads(r.evidence_spans_json or "[]")
    eligible = is_deliverable_eligible(r.status, r.category)
    return RequirementOut(
        id=r.code,
        db_id=r.id,
        title=r.title,
        category=r.category,  # type: ignore
        status=r.status,      # type: ignore
        source_quote=r.source_quote,
        evidence_verified=r.evidence_verified,
        evidence_spans=[EvidenceSpan(**s) for s in spans_data],
        reason=r.reason,
        decision_note=r.decision_note,
        resolved_at=r.resolved_at,
        manually_confirmed=bool(r.manually_confirmed),
        deliverable_eligible=eligible,
        deliverable_checked=bool(r.deliverable_checked) if eligible else False,
    )


def _question_to_out(q: Question) -> QuestionOut:
    return QuestionOut(
        id=q.code,
        db_id=q.id,
        requirement_id=q.requirement_code,
        question=q.question,
        priority=q.priority,  # type: ignore
        answer=q.answer,
        answered_at=q.answered_at,
    )


def _brief_to_out(brief: Brief) -> BriefOut:
    return BriefOut(
        id=brief.id,
        project_id=brief.project_id,
        version_id=brief.version_id,
        content=brief.content,
        version=int(brief.version or 1),
        updated_at=brief.updated_at,
    )


def build_response_from_db(analysis: Analysis, project_id: str) -> AnalysisResponse:
    ordered_reqs = sorted(analysis.requirements, key=lambda r: _code_sort_key(r.code))
    ordered_qs = sorted(analysis.questions, key=lambda q: _code_sort_key(q.code))

    reqs_out = [_requirement_to_out(r) for r in ordered_reqs]
    questions_out = [_question_to_out(q) for q in ordered_qs]
    summary = compute_summary(reqs_out)
    readiness = compute_readiness(reqs_out)

    return AnalysisResponse(
        analysis_id=analysis.id,
        project_id=project_id,
        version_id=analysis.version_id,
        status=analysis.status,  # type: ignore
        readiness=readiness,
        project_name=analysis.project_name,
        summary=summary,
        requirements=reqs_out,
        questions=questions_out,
    )


def _get_latest_analysis_for_version(version: RequestVersion) -> Analysis | None:
    if not version.analyses:
        return None
    return sorted(version.analyses, key=lambda a: (a.created_at or datetime.min, a.id))[-1]


def ensure_latest_analysis(analysis: Analysis) -> None:
    """Prevent mutations on stale/superseded analysis snapshots."""
    latest = _get_latest_analysis_for_version(analysis.version)
    if latest is None or latest.id != analysis.id:
        raise ResolutionError(
            status_code=409,
            code="STALE_ANALYSIS",
            message="This analysis has been superseded by a newer analysis for this version. Refresh and edit the latest analysis.",
        )


def analysis_has_user_resolutions(analysis: Analysis) -> bool:
    for r in analysis.requirements:
        if (
            r.resolved_at is not None
            or bool(r.manually_confirmed)
            or bool(r.decision_note and r.decision_note.strip())
            or r.status == "out_of_scope"
            or bool(r.deliverable_checked)
        ):
            return True
    for q in analysis.questions:
        if q.answer and q.answer.strip():
            return True
    return False


def _sync_latest_brief(
    db: Session,
    project_id: str,
    version_id: str,
    analysis_response: AnalysisResponse,
    changed_requirement_codes: set[str] | None = None,
    changed_question_codes: set[str] | None = None,
    expected_brief_version: int | None = None,
) -> Brief | None:
    matching = (
        db.query(Brief)
        .filter(Brief.project_id == project_id, Brief.version_id == version_id)
        .all()
    )
    if not matching:
        return None
    brief = sorted(matching, key=lambda b: (b.updated_at or datetime.min, b.id))[-1]
    current_version = int(brief.version or 1)
    if expected_brief_version is not None and current_version != expected_brief_version:
        raise ResolutionError(
            status_code=409,
            code="BRIEF_CONFLICT",
            message="The brief was modified concurrently. Refresh the brief before saving changes.",
        )

    synced = sync_brief_with_analysis(
        brief.content,
        analysis_response,
        changed_requirement_codes=changed_requirement_codes,
        changed_question_codes=changed_question_codes,
    )
    if synced != brief.content:
        brief.content = synced
        brief.version = current_version + 1
        brief.updated_at = datetime.now(timezone.utc)
    return brief


def _apply_requirement_update_fields(req: Requirement, status: str | None, decision_note_set: bool, decision_note_raw: str | None, deliverable_checked: bool | None) -> None:
    normalized_note: str | None = None
    if decision_note_set:
        cleaned = (decision_note_raw or "").strip()
        normalized_note = cleaned if cleaned else None

    target_status = status if status is not None else req.status
    prev_status = req.status
    note_for_check = normalized_note if decision_note_set else (req.decision_note.strip() if req.decision_note else None)

    if status == "confirmed" and prev_status in ("unclear", "missing"):
        if not note_for_check:
            raise ResolutionError(
                status_code=400,
                code="INVALID_INPUT",
                message="A non-empty decision_note is required when promoting an unclear or missing requirement to confirmed.",
            )
        req.status = "confirmed"
        req.manually_confirmed = True
        req.resolved_at = datetime.now(timezone.utc)
        if decision_note_set:
            req.decision_note = normalized_note
    elif status == "out_of_scope":
        req.status = "out_of_scope"
        req.manually_confirmed = False
        req.resolved_at = datetime.now(timezone.utc)
        req.deliverable_checked = False
        if decision_note_set:
            req.decision_note = normalized_note
    elif status in ("unclear", "missing"):
        req.status = status
        req.manually_confirmed = False
        req.resolved_at = None
        req.deliverable_checked = False
        if decision_note_set:
            req.decision_note = normalized_note
    elif status == "confirmed":
        req.status = "confirmed"
        if decision_note_set:
            req.decision_note = normalized_note
        if prev_status != "confirmed":
            req.resolved_at = datetime.now(timezone.utc)
    else:
        if decision_note_set:
            req.decision_note = normalized_note

    if deliverable_checked is not None:
        if deliverable_checked and not is_deliverable_eligible(target_status, req.category):
            raise ResolutionError(
                status_code=400,
                code="INVALID_INPUT",
                message="Deliverable completion is only allowed for confirmed feature or objective requirements.",
            )
        req.deliverable_checked = deliverable_checked if is_deliverable_eligible(target_status, req.category) else False
    elif not is_deliverable_eligible(req.status, req.category):
        req.deliverable_checked = False


def update_requirement_resolution(
    db: Session,
    req: Requirement,
    payload: RequirementUpdateIn,
) -> RequirementResolutionOut:
    fields_set = payload.model_fields_set
    if not ({"status", "decision_note", "deliverable_checked"} & fields_set):
        raise ResolutionError(
            status_code=400,
            code="INVALID_INPUT",
            message="Provide at least one of status, decision_note, or deliverable_checked.",
        )

    analysis = req.analysis
    version = analysis.version
    ensure_latest_analysis(analysis)

    _apply_requirement_update_fields(
        req,
        status=payload.status,
        decision_note_set="decision_note" in fields_set,
        decision_note_raw=payload.decision_note,
        deliverable_checked=payload.deliverable_checked,
    )
    db.flush()

    analysis_response = build_response_from_db(analysis, version.project_id)
    should_sync_brief = ("status" in fields_set) or ("decision_note" in fields_set)
    synced_brief: Brief | None = None
    if should_sync_brief:
        synced_brief = _sync_latest_brief(
            db,
            project_id=version.project_id,
            version_id=version.id,
            analysis_response=analysis_response,
            changed_requirement_codes={req.code},
            expected_brief_version=payload.expected_brief_version,
        )

    db.commit()
    db.refresh(req)
    if synced_brief is not None:
        db.refresh(synced_brief)

    refreshed_analysis = build_response_from_db(analysis, version.project_id)
    return RequirementResolutionOut(
        requirement=_requirement_to_out(req),
        analysis_id=analysis.id,
        summary=refreshed_analysis.summary,
        readiness=refreshed_analysis.readiness,
        brief=_brief_to_out(synced_brief) if synced_brief is not None else None,
    )


def update_question_answer(
    db: Session,
    question: Question,
    payload: QuestionUpdateIn,
) -> QuestionAnswerOut:
    """
    Record or clear a client answer on a clarification question.
    Never auto-confirms the linked requirement unless confirm_requirement=True is explicitly requested.
    When confirm_requirement=True, both answer save and requirement promotion occur atomically.
    """
    analysis = question.analysis
    version = analysis.version
    ensure_latest_analysis(analysis)

    cleaned_answer = (payload.answer or "").strip()
    if cleaned_answer:
        question.answer = cleaned_answer
        question.answered_at = datetime.now(timezone.utc)
    else:
        question.answer = None
        question.answered_at = None

    changed_req_codes: set[str] | None = None
    updated_req: Requirement | None = None

    if payload.confirm_requirement:
        updated_req = next(
            (r for r in analysis.requirements if r.code == question.requirement_code),
            None,
        )
        if not updated_req:
            raise ResolutionError(
                status_code=404,
                code="REQUIREMENT_NOT_FOUND",
                message="Linked requirement not found for this question.",
            )
        effective_note = (payload.decision_note or "").strip() or cleaned_answer
        _apply_requirement_update_fields(
            updated_req,
            status="confirmed",
            decision_note_set=True,
            decision_note_raw=effective_note,
            deliverable_checked=None,
        )
        changed_req_codes = {updated_req.code}

    db.flush()

    analysis_response = build_response_from_db(analysis, version.project_id)
    synced_brief = _sync_latest_brief(
        db,
        project_id=version.project_id,
        version_id=version.id,
        analysis_response=analysis_response,
        changed_requirement_codes=changed_req_codes,
        changed_question_codes={question.code},
        expected_brief_version=payload.expected_brief_version,
    )

    db.commit()
    db.refresh(question)
    if updated_req is not None:
        db.refresh(updated_req)
    if synced_brief is not None:
        db.refresh(synced_brief)

    refreshed_analysis = build_response_from_db(analysis, version.project_id)
    return QuestionAnswerOut(
        question=_question_to_out(question),
        analysis_id=analysis.id,
        requirement=_requirement_to_out(updated_req) if updated_req is not None else None,
        summary=refreshed_analysis.summary,
        readiness=refreshed_analysis.readiness,
        brief=_brief_to_out(synced_brief) if synced_brief is not None else None,
    )


def run_version_analysis(
    db: Session,
    version: RequestVersion,
    force_reanalysis: bool = False,
    confirm_reset: bool = False,
) -> AnalysisResponse:
    latest = _get_latest_analysis_for_version(version)
    if not force_reanalysis and latest is not None:
        return build_response_from_db(latest, version.project_id)

    if force_reanalysis and latest is not None and not confirm_reset and analysis_has_user_resolutions(latest):
        raise ResolutionError(
            status_code=409,
            code="ANALYSIS_HAS_RESOLUTIONS",
            message=(
                "The current analysis contains resolved decisions, checklist progress, or recorded client answers. "
                "Set confirm_reset=true to create a fresh analysis."
            ),
        )

    provider = GeminiProvider()
    llm_result = provider.extract_requirements(version.original_text)

    validated_reqs: list[RequirementOut] = []
    index_to_code: dict[int, str] = {}

    for idx, item in enumerate(llm_result.requirements):
        req_code = f"REQ-{idx + 1:03d}"
        index_to_code[idx] = req_code

        candidate = RequirementOut(
            id=req_code,
            title=item.title,
            category=item.category,
            status=item.status,
            source_quote=item.source_quote,
            evidence_verified=False,
            evidence_spans=[],
            reason=item.reason,
        )
        validated = validate_requirement_evidence(version.original_text, candidate)
        validated_reqs.append(validated)

    unverified_count = sum(
        1 for r in validated_reqs if r.status != "missing" and not r.evidence_verified
    )
    overall_status = "partial" if unverified_count > 0 else "completed"

    analysis_row = Analysis(
        version_id=version.id,
        status=overall_status,
        model_name=provider.last_used_model,
        project_name=llm_result.project_name,
    )
    db.add(analysis_row)
    db.flush()

    for req in validated_reqs:
        db.add(
            Requirement(
                code=req.id,
                analysis_id=analysis_row.id,
                title=req.title,
                category=req.category,
                status=req.status,
                source_quote=req.source_quote,
                evidence_verified=req.evidence_verified,
                evidence_spans_json=json.dumps([s.model_dump() for s in req.evidence_spans]),
                reason=req.reason,
            )
        )

    q_counter = 1
    for q_item in llm_result.questions:
        target_code = index_to_code.get(q_item.requirement_index)
        if not target_code:
            continue
        db.add(
            Question(
                code=f"Q-{q_counter:03d}",
                analysis_id=analysis_row.id,
                requirement_code=target_code,
                question=q_item.question,
                priority=q_item.priority,
            )
        )
        q_counter += 1

    db.commit()
    db.refresh(analysis_row)
    return build_response_from_db(analysis_row, version.project_id)


def regenerate_analysis_questions(db: Session, analysis: Analysis) -> list[QuestionOut]:
    """
    Generate and persist clarification questions for unresolved requirements while:
    - preserving ALL questions that already have recorded client answers,
    - NOT suppressing additional necessary questions just because one question for a requirement is answered,
    - skipping exact duplicate question texts that are already answered,
    - assigning non-colliding sequential Q-### codes.
    """
    ensure_latest_analysis(analysis)

    answered_questions = [q for q in analysis.questions if q.answer and q.answer.strip()]
    unanswered_questions = [q for q in analysis.questions if not (q.answer and q.answer.strip())]

    answered_by_req: dict[str, list[dict[str, str]]] = {}
    answered_texts_by_req: dict[str, set[str]] = {}
    for aq in answered_questions:
        answered_by_req.setdefault(aq.requirement_code, []).append(
            {"question": aq.question, "answer": aq.answer.strip()}  # type: ignore[union-attr]
        )
        answered_texts_by_req.setdefault(aq.requirement_code, set()).add(
            aq.question.strip().lower()
        )

    unresolved = []
    for r in sorted(analysis.requirements, key=lambda req: _code_sort_key(req.code)):
        if r.status not in ("unclear", "missing"):
            continue
        entry: dict = {
            "requirement_id": r.code,
            "title": r.title,
            "category": r.category,
            "status": r.status,
            "reason": r.reason,
        }
        if r.code in answered_by_req:
            entry["already_answered_questions"] = answered_by_req[r.code]
        unresolved.append(entry)

    # Always remove obsolete unanswered questions; preserve all answered questions.
    if not unresolved:
        for existing in unanswered_questions:
            db.delete(existing)
        db.commit()
        return [
            _question_to_out(q)
            for q in sorted(answered_questions, key=lambda item: _code_sort_key(item.code))
        ]

    valid_codes = {item["requirement_id"] for item in unresolved}
    provider = GeminiProvider()
    result = provider.generate_questions(unresolved)

    for existing in unanswered_questions:
        db.delete(existing)
    db.flush()

    max_existing_num = max((_extract_code_number(q.code) for q in answered_questions), default=0)
    q_counter = max_existing_num + 1
    seen_texts_by_req: dict[str, set[str]] = {
        code: set(texts) for code, texts in answered_texts_by_req.items()
    }
    created_questions: list[Question] = []

    for q_item in result.questions:
        if q_item.requirement_id not in valid_codes:
            continue
        norm_text = q_item.question.strip().lower()
        if norm_text in seen_texts_by_req.get(q_item.requirement_id, set()):
            continue
        seen_texts_by_req.setdefault(q_item.requirement_id, set()).add(norm_text)

        row = Question(
            code=f"Q-{q_counter:03d}",
            analysis_id=analysis.id,
            requirement_code=q_item.requirement_id,
            question=q_item.question,
            priority=q_item.priority,
        )
        db.add(row)
        created_questions.append(row)
        q_counter += 1

    db.commit()
    all_questions = sorted(
        [*answered_questions, *created_questions],
        key=lambda item: _code_sort_key(item.code),
    )
    return [_question_to_out(q) for q in all_questions]
