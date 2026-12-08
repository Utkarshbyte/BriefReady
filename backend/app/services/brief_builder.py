from app.schemas.analysis import AnalysisResponse, RequirementOut


def _format_requirement_line(req: RequirementOut) -> str:
    quote = f' — *"{req.source_quote}"*' if req.source_quote else ""
    reason = f" ({req.reason})" if req.reason else ""
    badge = " [verified]" if req.evidence_verified else (" [unverified]" if req.status != "missing" else "")
    return f"- **{req.id} ({req.category})**: {req.title}{badge}{quote}{reason}"


def build_markdown_brief(project_name: str, version_number: int, analysis: AnalysisResponse) -> str:
    """Build a structured, evidence-backed Markdown brief from a validated analysis."""
    title = analysis.project_name or project_name
    confirmed = [r for r in analysis.requirements if r.status == "confirmed"]
    unclear = [r for r in analysis.requirements if r.status == "unclear"]
    missing = [r for r in analysis.requirements if r.status == "missing"]

    lines: list[str] = [
        f"# Project Brief: {title}",
        f"*Source: Request Version v{version_number} (`{analysis.version_id}`) · Analysis `{analysis.analysis_id}`*",
        "",
        "## 1. Confirmed Requirements",
    ]
    if confirmed:
        lines.extend(_format_requirement_line(r) for r in confirmed)
    else:
        lines.append("- None confirmed yet.")

    lines.extend(["", "## 2. Unclear / Needs Clarification"])
    if unclear:
        lines.extend(_format_requirement_line(r) for r in unclear)
    else:
        lines.append("- No unclear items flagged.")

    lines.extend(["", "## 3. Missing Decisions"])
    if missing:
        lines.extend(_format_requirement_line(r) for r in missing)
    else:
        lines.append("- No missing decisions detected.")

    lines.extend(["", "## 4. Client Clarification Questions"])
    if analysis.questions:
        for q in analysis.questions:
            lines.append(f"- **{q.id}** (`{q.requirement_id}`, {q.priority}): {q.question}")
    else:
        lines.append("- No open questions.")

    return "\n".join(lines) + "\n"
