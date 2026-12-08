from typing import Callable, Optional
from app.schemas.analysis import ScopeChangeOut

ImpactResolver = Callable[[list[dict]], dict[str, str]]

_RULE_HINTS: list[tuple[tuple[str, ...], str]] = [
    (
        ("login", "auth", "oauth", "sso", "password", "role", "permission", "admin"),
        "Advisory: May require authentication/authorization logic, role checks, and security testing.",
    ),
    (
        ("dashboard", "ui", "page", "screen", "portal", "mobile", "responsive", "form"),
        "Advisory: May introduce new UI screens or layout changes and require cross-device testing.",
    ),
    (
        ("api", "database", "sync", "export", "import", "webhook", "payment", "stripe", "integration"),
        "Advisory: May require backend endpoint/schema updates, external integration handling, and error-path testing.",
    ),
    (
        ("deadline", "launch", "date", "timeline", "fast", "latency", "performance", "hosting"),
        "Advisory: Affects delivery sequencing or non-functional targets; confirm expectations with the client.",
    ),
]


def deterministic_impact_note(change: ScopeChangeOut) -> Optional[str]:
    """Generate a rule-based advisory impact note without inventing costs or dates."""
    if change.type not in ("added", "modified"):
        return None

    text = f"{change.title} {change.old_evidence or ''} {change.new_evidence or ''}".lower()
    for keywords, note in _RULE_HINTS:
        if any(kw in text for kw in keywords):
            return note

    if change.type == "added":
        return "Advisory: New requirement adds implementation, validation, and testing surface area; confirm priority with the client."
    return "Advisory: Modified specification may affect existing interfaces, acceptance criteria, and regression testing."


def attach_impact_notes(
    changes: list[ScopeChangeOut],
    impact_resolver: Optional[ImpactResolver] = None,
) -> list[ScopeChangeOut]:
    """Attach advisory impact notes to Added and Modified changes."""
    actionable = [
        {
            "change_key": f"CHG-{idx + 1:03d}",
            "type": ch.type,
            "title": ch.title,
            "category": ch.category,
            "old_evidence": ch.old_evidence,
            "new_evidence": ch.new_evidence,
            "explanation": ch.explanation,
        }
        for idx, ch in enumerate(changes)
        if ch.type in ("added", "modified")
    ]

    llm_notes: dict[str, str] = {}
    if actionable and impact_resolver is not None:
        try:
            llm_notes = impact_resolver(actionable) or {}
        except Exception:
            llm_notes = {}

    for idx, ch in enumerate(changes):
        if ch.type not in ("added", "modified"):
            continue
        key = f"CHG-{idx + 1:03d}"
        ch.impact_note = llm_notes.get(key) or deterministic_impact_note(ch)

    return changes
