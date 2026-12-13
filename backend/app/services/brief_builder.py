import re
from app.schemas.analysis import AnalysisResponse, QuestionOut, RequirementOut

_SECTION_META: dict[str, tuple[str, str]] = {
    "confirmed": ("## 1. Confirmed Requirements", "- None confirmed yet."),
    "unclear": ("## 2. Unclear / Needs Clarification", "- No unclear items flagged."),
    "missing": ("## 3. Missing Decisions", "- No missing decisions detected."),
    "out_of_scope": ("## 4. Out of Scope", "- No items marked out of scope."),
}
_QUESTIONS_HEADING = "## 5. Client Clarification Questions"
_QUESTIONS_EMPTY = "- No open questions."
_RESOLUTIONS_FALLBACK_HEADING = "## Scope Resolutions & Client Answers"

_STATUS_LABEL = {
    "confirmed": "Confirmed",
    "unclear": "Unclear",
    "missing": "Missing",
    "out_of_scope": "Out of Scope",
}


def _inline(value: str) -> str:
    # Keep a managed Markdown bullet on one line so edits remove the whole old value.
    return " ".join(value.strip().splitlines())


def _format_requirement_line(req: RequirementOut) -> str:
    quote = f' — *"{req.source_quote}"*' if req.source_quote else ""
    reason = f" ({req.reason})" if req.reason else ""
    if req.status == "out_of_scope":
        badge = " [out of scope]"
    elif req.manually_confirmed and req.evidence_verified:
        badge = " [verified, manually confirmed]"
    elif req.manually_confirmed:
        badge = " [manually confirmed]"
    elif req.evidence_verified:
        badge = " [verified]"
    elif req.status != "missing":
        badge = " [unverified]"
    else:
        badge = ""

    decision = f" — Decision: *{_inline(req.decision_note)}*" if req.decision_note and req.decision_note.strip() else ""
    return f"- **{req.id} ({req.category})**: {req.title}{badge}{quote}{reason}{decision}"


def _format_question_line(q: QuestionOut) -> str:
    base = f"- **{q.id}** (`{q.requirement_id}`, {q.priority}): {q.question}"
    if q.answer and q.answer.strip():
        return f"{base} — *Client answer:* {_inline(q.answer)}"
    return base


def _format_fallback_req_line(req: RequirementOut) -> str:
    status_lbl = _STATUS_LABEL.get(req.status, req.status)
    note = f" — Decision: *{_inline(req.decision_note)}*" if req.decision_note and req.decision_note.strip() else ""
    tag = " (manually confirmed)" if req.manually_confirmed and not req.evidence_verified else ""
    return f"- **[{req.id}]** *{status_lbl}*{tag}: {req.title}{note}"


def _format_fallback_q_line(q: QuestionOut) -> str:
    ans = _inline(q.answer) if q.answer else ""
    return f"- **[{q.id}]** (`{q.requirement_id}`): {q.question} — *Client answer:* {ans}"


def build_markdown_brief(project_name: str, version_number: int, analysis: AnalysisResponse) -> str:
    """Build a structured, evidence-backed Markdown brief from a validated analysis."""
    title = analysis.project_name or project_name
    confirmed = [r for r in analysis.requirements if r.status == "confirmed"]
    unclear = [r for r in analysis.requirements if r.status == "unclear"]
    missing = [r for r in analysis.requirements if r.status == "missing"]
    out_of_scope = [r for r in analysis.requirements if r.status == "out_of_scope"]

    lines: list[str] = [
        f"# Project Brief: {title}",
        f"*Source: Request Version v{version_number} (`{analysis.version_id}`) · Analysis `{analysis.analysis_id}`*",
        "",
        _SECTION_META["confirmed"][0],
    ]
    lines.extend(_format_requirement_line(r) for r in confirmed) if confirmed else lines.append(_SECTION_META["confirmed"][1])

    lines.extend(["", _SECTION_META["unclear"][0]])
    lines.extend(_format_requirement_line(r) for r in unclear) if unclear else lines.append(_SECTION_META["unclear"][1])

    lines.extend(["", _SECTION_META["missing"][0]])
    lines.extend(_format_requirement_line(r) for r in missing) if missing else lines.append(_SECTION_META["missing"][1])

    lines.extend(["", _SECTION_META["out_of_scope"][0]])
    lines.extend(_format_requirement_line(r) for r in out_of_scope) if out_of_scope else lines.append(_SECTION_META["out_of_scope"][1])

    lines.extend(["", _QUESTIONS_HEADING])
    if analysis.questions:
        lines.extend(_format_question_line(q) for q in analysis.questions)
    else:
        lines.append(_QUESTIONS_EMPTY)

    return "\n".join(lines) + "\n"


def _code_line_regex(code: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*[-*•]\s+\*\*\[?{re.escape(code)}\]?(?:\*\*|\s|\(|:)")


def _find_section_bounds(lines: list[str], heading: str) -> tuple[int, int] | None:
    """Return (heading_idx, end_idx_exclusive) for an exact markdown '##' heading."""
    target = heading.strip().lower()
    for i, line in enumerate(lines):
        if line.strip().lower() == target:
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("## "):
                    end = j
                    break
            return (i, end)
    return None


def _is_standard_questions_heading(line: str) -> bool:
    stripped = line.strip().lower()
    return stripped in (
        "## 5. client clarification questions",
        "## 4. client clarification questions",
    )


def _find_questions_heading_index(lines: list[str]) -> tuple[int, int] | None:
    for i, line in enumerate(lines):
        if _is_standard_questions_heading(line):
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("## "):
                    end = j
                    break
            return (i, end)
    return None


def _remove_placeholder(body_lines: list[str], placeholders: set[str]) -> list[str]:
    return [ln for ln in body_lines if ln.strip() not in placeholders]


def _trim_trailing_blanks(body_lines: list[str]) -> list[str]:
    out = list(body_lines)
    while out and not out[-1].strip():
        out.pop()
    return out


def _insert_section_before_questions_or_end(lines: list[str], heading: str, body: list[str]) -> list[str]:
    q_bounds = _find_questions_heading_index(lines)
    block = [heading, *body, ""]
    if q_bounds is not None:
        idx = q_bounds[0]
        prefix = list(lines[:idx])
        if prefix and prefix[-1].strip():
            prefix.append("")
        return prefix + block + list(lines[idx:])
    out = list(lines)
    if out and out[-1].strip():
        out.append("")
    return out + [heading, *body]


def _upsert_bullet_in_section(
    lines: list[str],
    heading: str,
    code: str,
    new_line: str,
    placeholders: set[str],
) -> list[str]:
    bounds = _find_section_bounds(lines, heading)
    if bounds is None:
        return lines
    start, end = bounds
    body = list(lines[start + 1 : end])
    trailing_blank = bool(body and not body[-1].strip())
    body = _remove_placeholder(body, placeholders)
    pattern = _code_line_regex(code)

    replaced = False
    new_body: list[str] = []
    for ln in body:
        if pattern.match(ln):
            if not replaced:
                new_body.append(new_line)
                replaced = True
            # Drop any duplicate entries for the same code in this section
            continue
        new_body.append(ln)

    if not replaced:
        new_body = _trim_trailing_blanks(new_body)
        new_body.append(new_line)

    new_body = _trim_trailing_blanks(new_body)
    if trailing_blank:
        new_body.append("")
    return lines[: start + 1] + new_body + lines[end:]


def _remove_bullet_from_section(
    lines: list[str],
    heading: str,
    code: str,
    empty_placeholder: str,
    all_placeholders: set[str],
) -> list[str]:
    bounds = _find_section_bounds(lines, heading)
    if bounds is None:
        return lines
    start, end = bounds
    body = list(lines[start + 1 : end])
    trailing_blank = bool(body and not body[-1].strip())
    pattern = _code_line_regex(code)

    kept = [ln for ln in body if not pattern.match(ln)]
    if len(kept) == len(body):
        return lines

    non_empty = [ln for ln in kept if ln.strip() and ln.strip() not in all_placeholders]
    if not non_empty:
        kept = [empty_placeholder]
    else:
        kept = _trim_trailing_blanks(kept)

    if trailing_blank:
        kept.append("")
    return lines[: start + 1] + kept + lines[end:]


def sync_brief_with_analysis(
    existing_content: str,
    analysis: AnalysisResponse,
    changed_requirement_codes: set[str] | None = None,
    changed_question_codes: set[str] | None = None,
) -> str:
    """
    Non-destructively synchronize requirement resolutions and client answers into an
    existing brief without overwriting unrelated manual edits or leaving contradictions.
    """
    ends_with_newline = existing_content.endswith("\n")
    lines = existing_content.splitlines()

    has_standard_sections = any(
        _find_section_bounds(lines, heading) is not None
        for heading, _ in _SECTION_META.values()
    )

    req_placeholders = {placeholder for _, placeholder in _SECTION_META.values()}
    req_targets = (
        [r for r in analysis.requirements if r.id in changed_requirement_codes]
        if changed_requirement_codes is not None
        else [
            r
            for r in analysis.requirements
            if r.resolved_at is not None
            or r.manually_confirmed
            or bool(r.decision_note and r.decision_note.strip())
            or r.status == "out_of_scope"
        ]
    )
    q_targets = (
        [q for q in analysis.questions if q.id in changed_question_codes]
        if changed_question_codes is not None
        else [q for q in analysis.questions if q.answer and q.answer.strip()]
    )

    fallback_items: list[tuple[str, str | None]] = []
    if has_standard_sections:
        # Ensure ## 4. Out of Scope exists when any requirement is marked out of scope
        if any(r.status == "out_of_scope" for r in req_targets) and _find_section_bounds(
            lines, _SECTION_META["out_of_scope"][0]
        ) is None:
            lines = _insert_section_before_questions_or_end(
                lines,
                _SECTION_META["out_of_scope"][0],
                [_SECTION_META["out_of_scope"][1]],
            )

        # Move/update each target requirement so it never appears in a contradictory section
        for req in req_targets:
            target_heading = _SECTION_META[req.status][0]
            for status_key, (sec_heading, sec_empty) in _SECTION_META.items():
                if status_key != req.status:
                    lines = _remove_bullet_from_section(
                        lines, sec_heading, req.id, sec_empty, req_placeholders
                    )
            if _find_section_bounds(lines, target_heading) is not None:
                fallback_items.append((req.id, None))
                lines = _upsert_bullet_in_section(
                    lines,
                    target_heading,
                    req.id,
                    _format_requirement_line(req),
                    req_placeholders,
                )
            else:
                # The author removed this heading. Keep the decision in the fallback section.
                fallback_items.append((req.id, _format_fallback_req_line(req)))

        q_bounds = _find_questions_heading_index(lines)
        if q_bounds is not None:
            q_heading = lines[q_bounds[0]].strip()
            for q in q_targets:
                fallback_items.append((q.id, None))
                lines = _upsert_bullet_in_section(
                    lines, q_heading, q.id, _format_question_line(q), {_QUESTIONS_EMPTY}
                )
            q_targets = []
    else:
        for req in req_targets:
            is_resolved = (
                req.resolved_at is not None
                or req.manually_confirmed
                or bool(req.decision_note and req.decision_note.strip())
                or req.status == "out_of_scope"
            )
            fallback_items.append((req.id, _format_fallback_req_line(req) if is_resolved else None))
    for q in q_targets:
        has_ans = bool(q.answer and q.answer.strip())
        fallback_items.append((q.id, _format_fallback_q_line(q) if has_ans else None))

    if any(line is not None for _, line in fallback_items) or _find_section_bounds(
        lines, _RESOLUTIONS_FALLBACK_HEADING
    ) is not None:
        if _find_section_bounds(lines, _RESOLUTIONS_FALLBACK_HEADING) is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(_RESOLUTIONS_FALLBACK_HEADING)
        for code, formatted in fallback_items:
            if formatted is not None:
                lines = _upsert_bullet_in_section(
                    lines, _RESOLUTIONS_FALLBACK_HEADING, code, formatted, set()
                )
            else:
                lines = _remove_bullet_from_section(
                    lines, _RESOLUTIONS_FALLBACK_HEADING, code, "", set()
                )

    result = "\n".join(lines)
    if ends_with_newline or existing_content == "":
        result += "\n"
    return result
