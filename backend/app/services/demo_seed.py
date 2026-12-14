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
                "- **5-page marketing website** - “5-page marketing website”\n"
                "- **Contact form** - “contact form”\n"
                "- **Client portal login** - “client portal login”\n"
                "- **Case study filters** - “case study filters”\n"
                "- **Target launch date May 15** - “Target launch date is May 15.”\n"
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
        "Please include order exports too; who handles hosting setup?"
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
                "- **Customer portal with email login** - “customer portal with email login”\n"
                "- **Mobile-friendly admin dashboard** - “admin dashboard”\n\n"
                "## Open Decisions\n"
                "- Define target dashboard speed and dataset size.\n"
                "- Confirm who owns hosting setup.\n"
            ),
        )
    )

    # Project 3: Meridian Health Portal (complex multi-stakeholder brief, 2 versions + comparison)
    m_v1_text = (
        "Hi team, consolidating notes from Dr. Patel, Ops, and Compliance for the Meridian Health Patient Portal. "
        "We need a patient intake flow with digital consent forms, appointment booking with SMS reminders, and a "
        "secure document upload area for lab results. Please include role-based access for front-desk staff vs. nurses. "
        "Compliance mentioned HIPAA readiness, though someone on our side isn't sure if we need full EHR integration "
        "with Athenahealth in Phase 1 or maybe just CSV exports for now. Ideally the interface feels super clean, calm, "
        "and fast on older clinic iPads. We'll provide the clinic branding and legal consent text, though copy for the "
        "patient FAQ is still up in the air. Target launch is sometime in Q2 depending on security sign-off."
    )
    m_v2_text = (
        "Follow-up after Tuesday's board review: keep the patient intake flow, digital consent forms, and role-based "
        "access for front-desk staff vs. nurses. Swap SMS reminders for both SMS and email reminders, and drop the "
        "lab-result document upload from Phase 1; compliance wants that deferred to Phase 2. Please add Spanish language "
        "support for intake forms and an automated insurance-card photo capture step. We've locked Athenahealth EHR sync "
        "as a Phase 1 requirement via their FHIR API, and our IT lead will supply sandbox credentials by March 30. "
        "Launch on 15 June 2027. Still want it to feel clean and fast on clinic iPads, and not sure yet who owns "
        "translating the Spanish copy."
    )

    p3 = Project(user_id=user.id, name="Meridian Health Portal")
    db.add(p3)
    db.flush()

    p3_v1 = RequestVersion(project_id=p3.id, version_number=1, original_text=m_v1_text)
    p3_v2 = RequestVersion(project_id=p3.id, version_number=2, original_text=m_v2_text)
    db.add_all([p3_v1, p3_v2])
    db.flush()

    m_a1 = Analysis(
        version_id=p3_v1.id,
        status="completed",
        model_name="demo-seed",
        project_name="Meridian Health Portal",
    )
    db.add(m_a1)
    db.flush()

    db.add_all([
        Requirement(
            code="REQ-001",
            analysis_id=m_a1.id,
            title="Patient intake flow with digital consent forms",
            category="feature",
            status="confirmed",
            source_quote="patient intake flow with digital consent forms",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "patient intake flow with digital consent forms"),
            reason=None,
        ),
        Requirement(
            code="REQ-002",
            analysis_id=m_a1.id,
            title="Appointment booking with SMS reminders",
            category="feature",
            status="confirmed",
            source_quote="appointment booking with SMS reminders",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "appointment booking with SMS reminders"),
            reason=None,
        ),
        Requirement(
            code="REQ-003",
            analysis_id=m_a1.id,
            title="Secure document upload for lab results",
            category="feature",
            status="confirmed",
            source_quote="secure document upload area for lab results",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "secure document upload area for lab results"),
            reason=None,
        ),
        Requirement(
            code="REQ-004",
            analysis_id=m_a1.id,
            title="Role-based access (front-desk vs. nurses)",
            category="feature",
            status="confirmed",
            source_quote="role-based access for front-desk staff vs. nurses",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "role-based access for front-desk staff vs. nurses"),
            reason=None,
        ),
        Requirement(
            code="REQ-005",
            analysis_id=m_a1.id,
            title="Athenahealth EHR integration vs. CSV export",
            category="constraint",
            status="unclear",
            source_quote="full EHR integration with Athenahealth in Phase 1 or maybe just CSV exports",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "full EHR integration with Athenahealth in Phase 1 or maybe just CSV exports"),
            reason="Stakeholders haven't decided between live EHR sync and manual CSV export for Phase 1.",
        ),
        Requirement(
            code="REQ-006",
            analysis_id=m_a1.id,
            title="HIPAA compliance scope & BAA requirements",
            category="constraint",
            status="unclear",
            source_quote="HIPAA readiness",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "HIPAA readiness"),
            reason="Specific technical controls (audit logs, BAA hosting, encryption rules) are not defined.",
        ),
        Requirement(
            code="REQ-007",
            analysis_id=m_a1.id,
            title="Patient FAQ copy ownership",
            category="responsibility",
            status="unclear",
            source_quote="copy for the patient FAQ is still up in the air",
            evidence_verified=True,
            evidence_spans_json=_span(m_v1_text, "copy for the patient FAQ is still up in the air"),
            reason="Branding and legal consent text are client-owned, but FAQ writing ownership is unassigned.",
        ),
        Requirement(
            code="REQ-008",
            analysis_id=m_a1.id,
            title="Confirmed Q2 launch date",
            category="deadline",
            status="missing",
            source_quote=None,
            evidence_verified=False,
            evidence_spans_json="[]",
            reason="Only mentions 'sometime in Q2 depending on security sign-off'.",
        ),
    ])

    db.add_all([
        Question(
            code="Q-001",
            analysis_id=m_a1.id,
            requirement_code="REQ-006",
            question="Which HIPAA compliance controls (BAA hosting, audit logging, retention policy) are required before launch?",
            priority="high",
        ),
        Question(
            code="Q-002",
            analysis_id=m_a1.id,
            requirement_code="REQ-005",
            question="Should Phase 1 integrate directly with Athenahealth via API, or start with manual CSV exports?",
            priority="high",
        ),
        Question(
            code="Q-003",
            analysis_id=m_a1.id,
            requirement_code="REQ-008",
            question="What is the target Q2 launch date once security sign-off is complete?",
            priority="medium",
        ),
        Question(
            code="Q-004",
            analysis_id=m_a1.id,
            requirement_code="REQ-007",
            question="Who on the Meridian team will write and approve the patient FAQ copy?",
            priority="low",
        ),
    ])

    m_a2 = Analysis(
        version_id=p3_v2.id,
        status="completed",
        model_name="demo-seed",
        project_name="Meridian Health Portal",
    )
    db.add(m_a2)
    db.flush()

    db.add_all([
        Requirement(
            code="REQ-001",
            analysis_id=m_a2.id,
            title="Patient intake flow with digital consent forms",
            category="feature",
            status="confirmed",
            source_quote="patient intake flow, digital consent forms",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "patient intake flow, digital consent forms"),
            reason=None,
        ),
        Requirement(
            code="REQ-002",
            analysis_id=m_a2.id,
            title="Role-based access (front-desk vs. nurses)",
            category="feature",
            status="confirmed",
            source_quote="role-based access for front-desk staff vs. nurses",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "role-based access for front-desk staff vs. nurses"),
            reason=None,
        ),
        Requirement(
            code="REQ-003",
            analysis_id=m_a2.id,
            title="SMS and email appointment reminders",
            category="feature",
            status="confirmed",
            source_quote="both SMS and email reminders",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "both SMS and email reminders"),
            reason=None,
        ),
        Requirement(
            code="REQ-004",
            analysis_id=m_a2.id,
            title="Spanish language support for intake forms",
            category="feature",
            status="confirmed",
            source_quote="Spanish language support for intake forms",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "Spanish language support for intake forms"),
            reason=None,
        ),
        Requirement(
            code="REQ-005",
            analysis_id=m_a2.id,
            title="Automated insurance-card photo capture",
            category="feature",
            status="confirmed",
            source_quote="automated insurance-card photo capture step",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "automated insurance-card photo capture step"),
            reason=None,
        ),
        Requirement(
            code="REQ-006",
            analysis_id=m_a2.id,
            title="Athenahealth EHR sync via FHIR API",
            category="feature",
            status="confirmed",
            source_quote="Athenahealth EHR sync as a Phase 1 requirement via their FHIR API",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "Athenahealth EHR sync as a Phase 1 requirement via their FHIR API"),
            reason=None,
        ),
        Requirement(
            code="REQ-007",
            analysis_id=m_a2.id,
            title="Target launch date June 15, 2027",
            category="deadline",
            status="confirmed",
            source_quote="Launch on 15 June 2027.",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "Launch on 15 June 2027."),
            reason=None,
        ),
        Requirement(
            code="REQ-008",
            analysis_id=m_a2.id,
            title="Spanish translation ownership",
            category="responsibility",
            status="unclear",
            source_quote="not sure yet who owns translating the Spanish copy",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "not sure yet who owns translating the Spanish copy"),
            reason="Spanish intake UI is in scope, but clinical copy translation ownership is unassigned.",
        ),
        Requirement(
            code="REQ-009",
            analysis_id=m_a2.id,
            title="Clinic iPad minimum OS & performance target",
            category="constraint",
            status="unclear",
            source_quote="clean and fast on clinic iPads",
            evidence_verified=True,
            evidence_spans_json=_span(m_v2_text, "clean and fast on clinic iPads"),
            reason="Supported iPadOS versions and target page load times are unspecified.",
        ),
    ])

    db.add_all([
        Question(
            code="Q-001",
            analysis_id=m_a2.id,
            requirement_code="REQ-008",
            question="Will Meridian's clinical team provide certified Spanish medical translations, or should our agency include translation in scope?",
            priority="high",
        ),
        Question(
            code="Q-002",
            analysis_id=m_a2.id,
            requirement_code="REQ-009",
            question="Which iPad models and iPadOS versions are deployed in the clinics so we can test performance accurately?",
            priority="medium",
        ),
    ])

    db.add(
        Brief(
            project_id=p3.id,
            version_id=p3_v2.id,
            content=(
                "# Project Brief: Meridian Health Portal (v2)\n\n"
                "## Confirmed Scope\n"
                "- **Patient intake flow & digital consent forms** - “patient intake flow, digital consent forms”\n"
                "- **Role-based access (front-desk vs. nurses)** - “role-based access for front-desk staff vs. nurses”\n"
                "- **SMS and email reminders** - “both SMS and email reminders”\n"
                "- **Spanish intake forms** - “Spanish language support for intake forms”\n"
                "- **Insurance-card photo capture** - “automated insurance-card photo capture step”\n"
                "- **Athenahealth FHIR API sync** - “Athenahealth EHR sync as a Phase 1 requirement via their FHIR API”\n"
                "- **Target launch** - “Launch on 15 June 2027.”\n\n"
                "## Open Decisions\n"
                "- Confirm ownership of Spanish medical copy translation.\n"
                "- Specify supported clinic iPad models and iPadOS versions.\n"
            ),
        )
    )

    m_cmp = ScopeComparison(
        project_id=p3.id,
        old_version_id=p3_v1.id,
        new_version_id=p3_v2.id,
    )
    db.add(m_cmp)
    db.flush()

    db.add_all([
        ScopeChange(
            comparison_id=m_cmp.id,
            new_requirement_id="REQ-004",
            title="Spanish language support for intake forms",
            category="feature",
            change_type="added",
            new_evidence="Spanish language support for intake forms",
            explanation="Added bilingual intake requirement in v2.",
            impact_note="Requires localization plumbing, RTL/text-expansion QA, and translated consent forms.",
        ),
        ScopeChange(
            comparison_id=m_cmp.id,
            new_requirement_id="REQ-005",
            title="Automated insurance-card photo capture",
            category="feature",
            change_type="added",
            new_evidence="automated insurance-card photo capture step",
            explanation="Added camera/OCR capture step in v2.",
            impact_note="Requires iPad camera permissions, image compression, and OCR/fallback review UI.",
        ),
        ScopeChange(
            comparison_id=m_cmp.id,
            old_requirement_id="REQ-005",
            new_requirement_id="REQ-006",
            title="Athenahealth EHR sync via FHIR API",
            category="feature",
            change_type="modified",
            old_evidence="full EHR integration with Athenahealth in Phase 1 or maybe just CSV exports",
            new_evidence="Athenahealth EHR sync as a Phase 1 requirement via their FHIR API",
            explanation="Upgraded from undecided (EHR vs. CSV) to confirmed Phase 1 FHIR integration.",
            impact_note="Locks in backend FHIR client, OAuth/sandbox testing, and March 30 credential dependency.",
        ),
        ScopeChange(
            comparison_id=m_cmp.id,
            old_requirement_id="REQ-002",
            new_requirement_id="REQ-003",
            title="Appointment reminders (SMS -> SMS + Email)",
            category="feature",
            change_type="modified",
            old_evidence="appointment booking with SMS reminders",
            new_evidence="both SMS and email reminders",
            explanation="Expanded reminder channels from SMS-only to SMS and email.",
            impact_note="Adds transactional email templates and patient notification preference toggles.",
        ),
        ScopeChange(
            comparison_id=m_cmp.id,
            old_requirement_id="REQ-003",
            title="Secure document upload for lab results",
            category="feature",
            change_type="no_longer_mentioned",
            old_evidence="secure document upload area for lab results",
            explanation="Explicitly deferred to Phase 2 after board compliance review.",
            impact_note="Removes Phase 1 encrypted file-storage and lab-viewer scope.",
        ),
    ])

    db.commit()
