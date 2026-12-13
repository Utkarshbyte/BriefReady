import re
from difflib import SequenceMatcher
from typing import Callable, Optional
from sqlalchemy.orm import Session
from app.ai.provider import GeminiProvider, LLMProviderError
from app.models.entities import Analysis, Project, RequestVersion, ScopeChange, ScopeComparison
from app.schemas.analysis import (
    ComparisonResponse,
    ComparisonSummary,
    RequirementOut,
    ScopeChangeOut,
)
from app.services.analysis_service import build_response_from_db
from app.services.impact_assessor import ImpactResolver, attach_impact_notes

SemanticResolver = Callable[[list[dict]], dict[str, tuple[str, str]]]

_STOPWORDS = {
    "a", "an", "and", "as", "at", "be", "by", "for", "from", "in", "into",
    "is", "it", "of", "on", "or", "plus", "should", "that", "the", "to", "with",
}


def _normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _content_tokens(value: Optional[str]) -> set[str]:
    norm = _normalize_text(value)
    return {t for t in norm.split() if t and t not in _STOPWORDS}


def _extract_numbers(value: Optional[str]) -> list[str]:
    if not value:
        return []
    return re.findall(r"\d+(?:\.\d+)?", value)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _sequence_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _pair_similarity(old_req: RequirementOut, new_req: RequirementOut) -> float:
    old_title = _normalize_text(old_req.title)
    new_title = _normalize_text(new_req.title)
    old_title_tokens = _content_tokens(old_req.title)
    new_title_tokens = _content_tokens(new_req.title)

    title_seq = _sequence_ratio(old_title, new_title)
    title_tok = _jaccard(old_title_tokens, new_title_tokens)
    title_score = max(title_seq, title_tok)

    old_quote = _normalize_text(old_req.source_quote)
    new_quote = _normalize_text(new_req.source_quote)
    old_quote_tokens = _content_tokens(old_req.source_quote)
    new_quote_tokens = _content_tokens(new_req.source_quote)

    quote_score = 0.0
    if old_quote and new_quote:
        quote_score = max(
            _sequence_ratio(old_quote, new_quote),
            _jaccard(old_quote_tokens, new_quote_tokens),
        )

    # Reject accidental character-subsequence matches (e.g. "blog section" vs "customer login")
    all_old_tokens = old_title_tokens | old_quote_tokens
    all_new_tokens = new_title_tokens | new_quote_tokens
    if not (all_old_tokens & all_new_tokens) and title_seq < 0.72:
        return 0.0

    base_score = (0.72 * title_score) + (0.28 * quote_score)
    if max(title_score, quote_score) < 0.38:
        return base_score

    cat_bonus = 0.10 if old_req.category == new_req.category else -0.05
    return max(0.0, min(1.0, base_score + cat_bonus))


def _are_materially_equivalent(old_req: RequirementOut, new_req: RequirementOut) -> bool:
    if old_req.status != new_req.status:
        return False

    old_title = _normalize_text(old_req.title)
    new_title = _normalize_text(new_req.title)
    old_quote = _normalize_text(old_req.source_quote)
    new_quote = _normalize_text(new_req.source_quote)

    # Numeric constraints (e.g., "5 pages" vs "8 pages", "2 seconds" vs "500ms") must match
    if _extract_numbers(old_req.title) != _extract_numbers(new_req.title):
        return False
    if _extract_numbers(old_req.source_quote) != _extract_numbers(new_req.source_quote):
        return False

    if old_req.status in ("missing", "out_of_scope") and new_req.status == old_req.status:
        return _sequence_ratio(old_title, new_title) >= 0.85

    if old_quote == new_quote and _sequence_ratio(old_title, new_title) >= 0.85:
        return True

    if old_quote and new_quote:
        quote_sim = _sequence_ratio(old_quote, new_quote)
        quote_tok = _jaccard(_content_tokens(old_req.source_quote), _content_tokens(new_req.source_quote))
        return max(quote_sim, quote_tok) >= 0.88 and _sequence_ratio(old_title, new_title) >= 0.80

    return False


def _is_clear_same_topic_modification(old_req: RequirementOut, new_req: RequirementOut) -> bool:
    """True when deterministic evidence clearly shows same requirement with changed scope/status."""
    old_title = _normalize_text(old_req.title)
    new_title = _normalize_text(new_req.title)
    title_sim = max(
        _sequence_ratio(old_title, new_title),
        _jaccard(_content_tokens(old_req.title), _content_tokens(new_req.title)),
    )

    # Missing decision in v1 that became confirmed/unclear in v2 (or vice versa)
    if old_req.category == new_req.category and title_sim >= 0.85 and old_req.status != new_req.status:
        return True

    # Same title/category, different numeric specs or expanded quote
    if old_req.category == new_req.category and title_sim >= 0.88 and not _are_materially_equivalent(old_req, new_req):
        return True

    return False


def compare_requirement_sets(
    old_requirements: list[RequirementOut],
    new_requirements: list[RequirementOut],
    semantic_resolver: Optional[SemanticResolver] = None,
    impact_resolver: Optional[ImpactResolver] = None,
) -> list[ScopeChangeOut]:
    """
    Pure, testable Scope Comparison Engine.
    Compares plain RequirementOut lists without requiring a DB or live LLM.
    """
    old_by_id = {r.id: r for r in old_requirements}
    new_by_id = {r.id: r for r in new_requirements}

    # Build scored candidate pairs and greedily enforce strict 1-to-1 matching
    scored_candidates: list[tuple[float, str, str]] = []
    for old_req in old_requirements:
        for new_req in new_requirements:
            score = _pair_similarity(old_req, new_req)
            if score >= 0.50:
                scored_candidates.append((score, old_req.id, new_req.id))

    scored_candidates.sort(key=lambda item: item[0], reverse=True)

    matched_old: set[str] = set()
    matched_new: set[str] = set()
    paired: list[tuple[float, RequirementOut, RequirementOut]] = []

    for score, old_id, new_id in scored_candidates:
        if old_id in matched_old or new_id in matched_new:
            continue
        matched_old.add(old_id)
        matched_new.add(new_id)
        paired.append((score, old_by_id[old_id], new_by_id[new_id]))

    changes: list[ScopeChangeOut] = []
    uncertain_pairs: list[tuple[str, RequirementOut, RequirementOut]] = []

    for score, old_req, new_req in paired:
        if _are_materially_equivalent(old_req, new_req):
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="unchanged",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation="Requirement remained materially equivalent across versions.",
                )
            )
        elif _is_clear_same_topic_modification(old_req, new_req):
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="modified",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation=(
                        f"Material change detected ({old_req.status} -> {new_req.status}) "
                        f"for '{new_req.title}'."
                    ),
                )
            )
        else:
            pair_id = f"PAIR-{len(uncertain_pairs) + 1:03d}"
            uncertain_pairs.append((pair_id, old_req, new_req))

    # Stage 2: Resolve uncertain candidate pairs via semantic_resolver or send to needs_review
    verdicts: dict[str, tuple[str, str]] = {}
    if uncertain_pairs and semantic_resolver is not None:
        payload = [
            {
                "pair_id": pair_id,
                "old": {
                    "id": old_req.id,
                    "title": old_req.title,
                    "category": old_req.category,
                    "status": old_req.status,
                    "source_quote": old_req.source_quote,
                },
                "new": {
                    "id": new_req.id,
                    "title": new_req.title,
                    "category": new_req.category,
                    "status": new_req.status,
                    "source_quote": new_req.source_quote,
                },
            }
            for pair_id, old_req, new_req in uncertain_pairs
        ]
        try:
            verdicts = semantic_resolver(payload) or {}
        except Exception:
            verdicts = {}

    for pair_id, old_req, new_req in uncertain_pairs:
        verdict_info = verdicts.get(pair_id)
        if not verdict_info:
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="needs_review",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation="Uncertain requirement correspondence; human review required.",
                )
            )
            continue

        verdict, explanation = verdict_info
        if verdict == "equivalent":
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="unchanged",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation=explanation or "Semantically equivalent across versions.",
                )
            )
        elif verdict == "modified":
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="modified",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation=explanation or "Requirement specification changed in revised request.",
                )
            )
        elif verdict == "unrelated":
            # Unpair so old becomes no_longer_mentioned and new becomes added
            matched_old.discard(old_req.id)
            matched_new.discard(new_req.id)
        else:
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="needs_review",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=new_req.id,
                    old_evidence=old_req.source_quote,
                    new_evidence=new_req.source_quote,
                    explanation="Unrecognized comparison verdict; flagged for review.",
                )
            )

    # Unmatched new requirements -> Added
    for new_req in new_requirements:
        if new_req.id not in matched_new:
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="added",
                    title=new_req.title,
                    category=new_req.category,
                    old_requirement_id=None,
                    new_requirement_id=new_req.id,
                    old_evidence=None,
                    new_evidence=new_req.source_quote,
                    explanation="Present in the revised request with no matching requirement in the earlier version.",
                )
            )

    # Unmatched old requirements -> No Longer Mentioned (never Cancelled)
    for old_req in old_requirements:
        if old_req.id not in matched_old:
            changes.append(
                ScopeChangeOut(
                    id=f"CHG-tmp-{len(changes) + 1}",
                    type="no_longer_mentioned",
                    title=old_req.title,
                    category=old_req.category,
                    old_requirement_id=old_req.id,
                    new_requirement_id=None,
                    old_evidence=old_req.source_quote,
                    new_evidence=None,
                    explanation="Absent from the revised request; confirm with client rather than assuming cancellation.",
                )
            )

    # Deterministic display ordering & sequential IDs
    order_rank = {
        "added": 0,
        "modified": 1,
        "needs_review": 2,
        "no_longer_mentioned": 3,
        "unchanged": 4,
    }
    changes.sort(key=lambda c: order_rank.get(c.type, 99))
    for idx, ch in enumerate(changes):
        ch.id = f"CHG-{idx + 1:03d}"

    return attach_impact_notes(changes, impact_resolver=impact_resolver)


def build_comparison_response(comparison: ScopeComparison) -> ComparisonResponse:
    changes_out = [
        ScopeChangeOut(
            id=ch.id,
            type=ch.change_type,  # type: ignore
            title=ch.title,
            category=ch.category,  # type: ignore
            old_requirement_id=ch.old_requirement_id,
            new_requirement_id=ch.new_requirement_id,
            old_evidence=ch.old_evidence,
            new_evidence=ch.new_evidence,
            explanation=ch.explanation,
            impact_note=ch.impact_note,
        )
        for ch in comparison.changes
    ]
    summary = ComparisonSummary(
        added=sum(1 for c in changes_out if c.type == "added"),
        modified=sum(1 for c in changes_out if c.type == "modified"),
        unchanged=sum(1 for c in changes_out if c.type == "unchanged"),
        no_longer_mentioned=sum(1 for c in changes_out if c.type == "no_longer_mentioned"),
        needs_review=sum(1 for c in changes_out if c.type == "needs_review"),
    )
    return ComparisonResponse(
        comparison_id=comparison.id,
        project_id=comparison.project_id,
        old_version_id=comparison.old_version_id,
        new_version_id=comparison.new_version_id,
        created_at=comparison.created_at,
        summary=summary,
        changes=changes_out,
    )


def run_scope_comparison(
    db: Session,
    project: Project,
    old_version: RequestVersion,
    new_version: RequestVersion,
    use_llm: bool = True,
) -> ComparisonResponse:
    old_latest: Analysis = sorted(old_version.analyses, key=lambda a: a.created_at)[-1]
    new_latest: Analysis = sorted(new_version.analyses, key=lambda a: a.created_at)[-1]

    old_analysis = build_response_from_db(old_latest, project.id)
    new_analysis = build_response_from_db(new_latest, project.id)

    semantic_resolver: Optional[SemanticResolver] = None
    impact_resolver: Optional[ImpactResolver] = None

    if use_llm:
        try:
            provider = GeminiProvider()

            def _resolve_semantic(pairs: list[dict]) -> dict[str, tuple[str, str]]:
                res = provider.compare_scope_pairs(pairs)
                return {v.pair_id: (v.verdict, v.explanation) for v in res.verdicts}

            def _resolve_impact(items: list[dict]) -> dict[str, str]:
                res = provider.assess_scope_impact(items)
                return {item.change_key: item.impact_note for item in res.impacts}

            semantic_resolver = _resolve_semantic
            impact_resolver = _resolve_impact
        except LLMProviderError:
            # Graceful deterministic fallback if LLM provider is unavailable
            semantic_resolver = None
            impact_resolver = None

    computed_changes = compare_requirement_sets(
        old_analysis.requirements,
        new_analysis.requirements,
        semantic_resolver=semantic_resolver,
        impact_resolver=impact_resolver,
    )

    comp_row = ScopeComparison(
        project_id=project.id,
        old_version_id=old_version.id,
        new_version_id=new_version.id,
    )
    db.add(comp_row)
    db.flush()

    for ch in computed_changes:
        db.add(
            ScopeChange(
                comparison_id=comp_row.id,
                old_requirement_id=ch.old_requirement_id,
                new_requirement_id=ch.new_requirement_id,
                title=ch.title,
                category=ch.category,
                change_type=ch.type,
                old_evidence=ch.old_evidence,
                new_evidence=ch.new_evidence,
                explanation=ch.explanation,
                impact_note=ch.impact_note,
            )
        )

    db.commit()
    db.refresh(comp_row)
    return build_comparison_response(comp_row)
