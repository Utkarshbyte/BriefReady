import json
from sqlalchemy.orm import Session
from app.ai.provider import GeminiProvider
from app.models.entities import Analysis, Question, RequestVersion, Requirement
from app.schemas.analysis import (
    AnalysisResponse,
    AnalysisSummary,
    EvidenceSpan,
    QuestionOut,
    RequirementOut,
    ReplyOut,
    RequirementEventOut,
)
from app.services.evidence_validator import validate_requirement_evidence


def build_response_from_db(analysis: Analysis, project_id: str) -> AnalysisResponse:
    reqs_out: list[RequirementOut] = []
    for r in analysis.requirements:
        spans_data = json.loads(r.evidence_spans_json or "[]")
        reqs_out.append(
            RequirementOut(
                id=r.code,
                database_id=r.id,
                title=r.title,
                category=r.category,  # type: ignore
                status=r.status,      # type: ignore
                source_quote=r.source_quote,
                evidence_verified=r.evidence_verified,
                evidence_spans=[EvidenceSpan(**s) for s in spans_data],
                reason=r.reason,
                decision_note=r.decision_note,
                completed=r.completed,
                resolved_at=r.resolved_at,
                history=[RequirementEventOut.model_validate(e, from_attributes=True) for e in sorted(r.events, key=lambda e: e.created_at)],
            )
        )

    questions_out = [
        QuestionOut(
            id=q.code,
            database_id=q.id,
            requirement_id=q.requirement_code,
            question=q.question,
            priority=q.priority,  # type: ignore
            reply=ReplyOut.model_validate(q.reply, from_attributes=True) if q.reply else None,
        )
        for q in analysis.questions
    ]

    confirmed = sum(1 for r in reqs_out if r.status == "confirmed")
    unclear = sum(1 for r in reqs_out if r.status == "unclear")
    missing = sum(1 for r in reqs_out if r.status == "missing")
    unverified_quotes = sum(
        1 for r in reqs_out if r.status in ("confirmed", "unclear") and not r.evidence_verified and not r.decision_note
    )

    return AnalysisResponse(
        analysis_id=analysis.id,
        project_id=project_id,
        version_id=analysis.version_id,
        status=analysis.status,  # type: ignore
        project_name=analysis.project_name,
        summary=AnalysisSummary(
            confirmed=confirmed,
            unclear=unclear,
            missing=missing,
            unverified_quotes=unverified_quotes,
            out_of_scope=sum(1 for r in reqs_out if r.status == "out_of_scope"),
        ),
        requirements=reqs_out,
        questions=questions_out,
        readiness="draft" if not reqs_out else ("review" if unclear or missing else "ready"),
    )


def run_version_analysis(
    db: Session, version: RequestVersion, force_reanalysis: bool = False
) -> AnalysisResponse:
    if not force_reanalysis and version.analyses:
        latest = sorted(version.analyses, key=lambda a: a.created_at)[-1]
        return build_response_from_db(latest, version.project_id)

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
    """Generate and persist clarification questions for unresolved requirements in an analysis."""
    unresolved = [
        {
            "requirement_id": r.code,
            "title": r.title,
            "category": r.category,
            "status": r.status,
            "reason": r.reason,
        }
        for r in analysis.requirements
        if r.status in ("unclear", "missing")
    ]
    if not unresolved:
        return []

    valid_codes = {item["requirement_id"] for item in unresolved}
    provider = GeminiProvider()
    result = provider.generate_questions(unresolved)

    for existing in list(analysis.questions):
        db.delete(existing)
    db.flush()

    created_questions: list[Question] = []
    q_counter = 1
    for q_item in result.questions:
        if q_item.requirement_id not in valid_codes:
            continue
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
    return [
        QuestionOut(
            id=q.code,
            requirement_id=q.requirement_code,
            question=q.question,
            priority=q.priority,  # type: ignore
        )
        for q in created_questions
    ]
