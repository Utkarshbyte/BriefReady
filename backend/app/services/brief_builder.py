from app.schemas.analysis import AnalysisResponse, RequirementOut

START = "<!-- briefready:workspace:start -->"
END = "<!-- briefready:workspace:end -->"


def _format_requirement_line(req: RequirementOut) -> str:
    quote = f' — *"{req.source_quote}"*' if req.source_quote else ""
    if req.decision_note:
        detail = f" — Decision: {req.decision_note} [user decision]"
    else:
        detail = f" ({req.reason})" if req.reason else ""
    badge = " [verified source]" if req.evidence_verified else ""
    check = f"[{'x' if req.completed else ' '}] " if req.status == "confirmed" and req.category in ("feature", "objective") else ""
    return f"- {check}**{req.id} ({req.category})**: {req.title}{badge}{quote}{detail}"


def build_markdown_brief(project_name: str, version_number: int, analysis: AnalysisResponse) -> str:
    title = analysis.project_name or project_name
    lines = [f"# Project Brief: {title}", f"*Source: Request Version v{version_number} (`{analysis.version_id}`) · Analysis `{analysis.analysis_id}`*", "", f"Readiness: {analysis.readiness}"]
    for heading, status in [("Confirmed Requirements", "confirmed"), ("Unclear / Needs Clarification", "unclear"), ("Missing Decisions", "missing"), ("Out of Scope", "out_of_scope")]:
        items = [r for r in analysis.requirements if r.status == status]
        lines += ["", f"## {heading}"]
        lines += [_format_requirement_line(r) for r in items] or ["- None."]
    open_ids = {r.id for r in analysis.requirements if r.status in ("unclear", "missing")}
    questions = [q for q in analysis.questions if q.requirement_id in open_ids]
    lines += ["", "## Open Client Clarification Questions"]
    lines += [f"- **{q.id}** (`{q.requirement_id}`, {q.priority}): {q.question}" for q in questions] or ["- No open questions."]
    lines += ["", "## Recorded Client Answers"]
    replies = [q for q in analysis.questions if q.reply]
    for q in replies:
        lines += [f"- **{q.id}** {q.question}", f"  Reply: {q.reply.content}", f"  Assessment: {q.reply.status}"]
        if q.reply.explanation:
            lines.append(f"  Reason: {q.reply.explanation}")
    if not replies:
        lines.append("- No answers recorded yet.")
    body = "\n".join(lines).replace("<!-- briefready:", "&lt;!-- briefready:")
    return START + "\n" + body + "\n" + END + "\n"


def merge_workspace_snapshot(content: str, generated: str) -> str:
    """Replace only the managed snapshot; retain free-form user notes outside it."""
    start, end = content.find(START), content.find(END)
    if 0 <= start < end:
        return content[:start] + generated.rstrip() + content[end + len(END):]
    if not content.strip():
        return generated
    return content.rstrip() + "\n\n## Current workspace scope (synchronized)\n" + generated
