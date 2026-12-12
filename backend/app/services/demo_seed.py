import json
from sqlalchemy.orm import Session
from app.models.entities import (
    Analysis,
    Brief,
    Project,
    Question,
    RequestVersion,
    Requirement,
    ScopeChange,
    ScopeComparison,
    User,
)


def seed_demo_workspace(db: Session, user: User) -> None:
    """Populate a newly provisioned demo account with realistic sample projects."""
    if db.query(Project).filter(Project.user_id == user.id).first():
        return

    # Project 1: Northstar Studio (2 versions + verified analyses + brief + comparison)
    v1_text = (
        "Hey team, we need a 5-page marketing website for Northstar Studio with a modern look, "
        "a contact form on the homepage, and a blog section. We'll send the brand colors next week "
        "and want to launch sometime next month."
    )
    v2_text = (
        "Update on Northstar Studio: keep the 5-page marketing website and contact form, "
        "skip the blog section for now, and add client portal login plus case study filters. "
        "Target launch date is May 15."
    )

    p1 = Project(user_id=user.id, name="Northstar Studio")
    db.add(p1)
    db.flush()

    p1_v1 = RequestVersion(project_id=p1.id, version_number=1, original_text=v1_text)
    p1_v2 = RequestVersion(project_id=p1.id, version_number=2, original_text=v2_text)
    db.add_all([p1_v1, p1_v2])
    db.flush()

    def _span(text: str, quote: str) -> str:
        idx = text.find(quote)
        if idx < 0:
            return "[]"
        return json.dumps(
            [{"quote": quote, "start": idx, "end": idx + len(quote), "verified": True, "multiple_matches": False}]
        )

    a1 = Analysis(
        version_id=p1_v1.id,
        status="completed",
        model_name="demo-seed",
        project_name="Northstar Studio",
    )
    db.add(a1)
    db.flush()

    db.add_all([
        Requirement(
            code="REQ-001",
            analysis_id=a1.id,
            title="5-page marketing website",
            category="feature",
            status="confirmed",
            source_quote="5-page marketing website",
            evidence_verified=True,
            evidence_spans_json=_span(v1_text, "5-page marketing website"),
            reason=None,
        ),
        Requirement(
            code="REQ-002",
            analysis_id=a1.id,
            title="Homepage contact form",
            category="feature",
            status="confirmed",
            source_quote="contact form on the homepage",
            evidence_verified=True,
            evidence_spans_json=_span(v1_text, "contact form on the homepage"),
            reason=None,
        ),
        Requirement(
            code="REQ-003",
            analysis_id=a1.id,
            title="Blog section",
            category="feature",
            status="confirmed",
            source_quote="a blog section",
            evidence_verified=True,
            evidence_spans_json=_span(v1_text, "a blog section"),
            reason=None,
        ),
        Requirement(
            code="REQ-004",
            analysis_id=a1.id,
            title="Visual direction and brand palette",
            category="constraint",
            status="unclear",
            source_quote="a modern look",
            evidence_verified=True,
            evidence_spans_json=_span(v1_text, "a modern look"),
            reason="Subjective style request; final brand colors are still pending.",
        ),
        Requirement(
            code="REQ-005",
            analysis_id=a1.id,
            title="Exact launch date",
            category="deadline",
            status="missing",
            source_quote=None,
            evidence_verified=False,
            evidence_spans_json="[]",
            reason="Client only said 'sometime next month'.",
        ),
    ])
    db.add_all([
        Question(
            code="Q-001",
            analysis_id=a1.id,
            requirement_code="REQ-004",
            question="Can you share 2–3 reference websites and your final brand colors before design starts?",
            priority="medium",
        ),
        Question(
            code="Q-002",
            analysis_id=a1.id,
            requirement_code="REQ-005",
            question="What exact launch date should we target on the schedule?",
            priority="high",
        ),
    ])

    a2 = Analysis(
        version_id=p1_v2.id,
        status="completed",
        model_name="demo-seed",
        project_name="Northstar Studio",
    )
    db.add(a2)
    db.flush()

    db.add_all([
        Requirement(
            code="REQ-001",
            analysis_id=a2.id,
            title="5-page marketing website",
            category="feature",
            status="confirmed",
            source_quote="5-page marketing website",
            evidence_verified=True,
            evidence_spans_json=_span(v2_text, "5-page marketing website"),
            reason=None,
        ),
        Requirement(
            code="REQ-002",
            analysis_id=a2.id,
            title="Contact form",
            category="feature",
            status="confirmed",
            source_quote="contact form",
            evidence_verified=True,
            evidence_spans_json=_span(v2_text, "contact form"),
            reason=None,
        ),
        Requirement(
            code="REQ-003",
            analysis_id=a2.id,
            title="Client portal login",
            category="feature",
            status="confirmed",
            source_quote="client portal login",
            evidence_verified=True,
            evidence_spans_json=_span(v2_text, "client portal login"),
            reason=None,
        ),
        Requirement(
            code="REQ-004",
            analysis_id=a2.id,
            title="Case study filters",
            category="feature",
            status="confirmed",
            source_quote="case study filters",
            evidence_verified=True,
            evidence_spans_json=_span(v2_text, "case study filters"),
            reason=None,
        ),
        Requirement(
            code="REQ-005",
            analysis_id=a2.id,
            title="Target launch date May 15",
            category="deadline",
            status="confirmed",
            source_quote="Target launch date is May 15.",
            evidence_verified=True,
            evidence_spans_json=_span(v2_text, "Target launch date is May 15."),
            reason=None,
        ),
    ])

    db.add(
        Brief(
            project_id=p1.id,
            version_id=p1_v2.id,
            content=(
                "# Project Brief: Northstar Studio (v2)\n\n"
                "## Confirmed Scope\n"
                "- **5-page marketing website** — “5-page marketing website”\n"
                "- **Contact form** — “contact form”\n"
                "- **Client portal login** — “client portal login”\n"
                "- **Case study filters** — “case study filters”\n"
                "- **Target launch date May 15** — “Target launch date is May 15.”\n"
            ),
        )
    )

    cmp_row = ScopeComparison(
        project_id=p1.id,
        old_version_id=p1_v1.id,
        new_version_id=p1_v2.id,
    )
    db.add(cmp_row)
    db.flush()

    db.add_all([
        ScopeChange(
            comparison_id=cmp_row.id,
            new_requirement_id="REQ-003",
            title="Client portal login",
            category="feature",
            change_type="added",
            new_evidence="client portal login",
            explanation="Added in v2 request.",
            impact_note="Adds user accounts, sign-in flow, and protected pages beyond the original brochure site.",
        ),
        ScopeChange(
            comparison_id=cmp_row.id,
            new_requirement_id="REQ-004",
            title="Case study filters",
            category="feature",
            change_type="added",
            new_evidence="case study filters",
            explanation="Added in v2 request.",
            impact_note="Requires category tagging and interactive filtering on the work showcase.",
        ),
        ScopeChange(
            comparison_id=cmp_row.id,
            old_requirement_id="REQ-005",
            new_requirement_id="REQ-005",
            title="Target launch date",
            category="deadline",
            change_type="modified",
            old_evidence="sometime next month",
            new_evidence="Target launch date is May 15.",
            explanation="Client replaced tentative timeline with a fixed May 15 launch date.",
            impact_note="Sets a firm delivery milestone while new portal features were added.",
        ),
        ScopeChange(
            comparison_id=cmp_row.id,
            old_requirement_id="REQ-003",
            title="Blog section",
            category="feature",
            change_type="no_longer_mentioned",
            old_evidence="a blog section",
            explanation="Client asked to skip the blog section in v2.",
            impact_note=None,
        ),
    ])

    # Project 2: Pulse Commerce Portal (1 version with open questions)
    p2_text = (
        "Hi team, we need a customer portal with email login and an admin dashboard. "
        "Make sure the dashboard loads super fast and works nicely on phones. "
        "Please include order exports too—who handles hosting setup?"
    )
    p2 = Project(user_id=user.id, name="Pulse Commerce Portal")
    db.add(p2)
    db.flush()

    p2_v1 = RequestVersion(project_id=p2.id, version_number=1, original_text=p2_text)
    db.add(p2_v1)
    db.flush()

    p2_a1 = Analysis(
        version_id=p2_v1.id,
        status="completed",
        model_name="demo-seed",
        project_name="Pulse Commerce Portal",
    )
    db.add(p2_a1)
    db.flush()

    db.add_all([
        Requirement(
            code="REQ-001",
            analysis_id=p2_a1.id,
            title="Customer portal with email login",
            category="feature",
            status="confirmed",
            source_quote="customer portal with email login",
            evidence_verified=True,
            evidence_spans_json=_span(p2_text, "customer portal with email login"),
            reason=None,
        ),
        Requirement(
            code="REQ-002",
            analysis_id=p2_a1.id,
            title="Mobile-friendly admin dashboard",
            category="feature",
            status="confirmed",
            source_quote="admin dashboard",
            evidence_verified=True,
            evidence_spans_json=_span(p2_text, "admin dashboard"),
            reason=None,
        ),
        Requirement(
            code="REQ-003",
            analysis_id=p2_a1.id,
            title="Fast dashboard load speed",
            category="constraint",
            status="unclear",
            source_quote="loads super fast",
            evidence_verified=True,
            evidence_spans_json=_span(p2_text, "loads super fast"),
            reason="Subjective performance expectation without a measurable target.",
        ),
        Requirement(
            code="REQ-004",
            analysis_id=p2_a1.id,
            title="Hosting ownership",
            category="responsibility",
            status="missing",
            source_quote="who handles hosting setup?",
            evidence_verified=True,
            evidence_spans_json=_span(p2_text, "who handles hosting setup?"),
            reason="Responsibility for hosting and deployment is still unassigned.",
        ),
    ])
    db.add_all([
        Question(
            code="Q-001",
            analysis_id=p2_a1.id,
            requirement_code="REQ-003",
            question="How quickly should dashboard screens load, and roughly how many orders will be shown at once?",
            priority="medium",
        ),
        Question(
            code="Q-002",
            analysis_id=p2_a1.id,
            requirement_code="REQ-004",
            question="Will your team provide the hosting account, or should we set up and manage hosting for you?",
            priority="high",
        ),
        Question(
            code="Q-003",
            analysis_id=p2_a1.id,
            requirement_code="REQ-002",
            question="What file format (CSV or Excel) do you need for order exports?",
            priority="low",
        ),
    ])
    db.add(
        Brief(
            project_id=p2.id,
            version_id=p2_v1.id,
            content=(
                "# Project Brief: Pulse Commerce Portal (v1)\n\n"
                "## Confirmed Scope\n"
                "- **Customer portal with email login** — “customer portal with email login”\n"
                "- **Mobile-friendly admin dashboard** — “admin dashboard”\n\n"
                "## Open Decisions\n"
                "- Define target dashboard speed and dataset size.\n"
                "- Confirm who owns hosting setup.\n"
            ),
        )
    )

    db.commit()
