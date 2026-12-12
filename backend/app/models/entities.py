import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, text
from sqlalchemy.orm import relationship
from app.db.database import Base


def generate_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class Project(Base):
    __tablename__ = "projects"

    id = Column(String, primary_key=True, default=lambda: generate_id("proj"))
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    versions = relationship("RequestVersion", back_populates="project", cascade="all, delete-orphan")
    briefs = relationship("Brief", back_populates="project", cascade="all, delete-orphan")
    comparisons = relationship("ScopeComparison", back_populates="project", cascade="all, delete-orphan")


class RequestVersion(Base):
    __tablename__ = "request_versions"

    id = Column(String, primary_key=True, default=lambda: generate_id("ver"))
    project_id = Column(String, ForeignKey("projects.id"), nullable=False)
    version_number = Column(Integer, nullable=False)
    original_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="versions")
    analyses = relationship("Analysis", back_populates="version", cascade="all, delete-orphan")


class Analysis(Base):
    __tablename__ = "analyses"

    id = Column(String, primary_key=True, default=lambda: generate_id("anl"))
    version_id = Column(String, ForeignKey("request_versions.id"), nullable=False)
    status = Column(String, nullable=False)  # "completed" or "partial"
    model_name = Column(String, nullable=False)
    project_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    version = relationship("RequestVersion", back_populates="analyses")
    requirements = relationship("Requirement", back_populates="analysis", cascade="all, delete-orphan")
    questions = relationship("Question", back_populates="analysis", cascade="all, delete-orphan")


class Requirement(Base):
    __tablename__ = "requirements"

    id = Column(String, primary_key=True, default=lambda: generate_id("rdb"))
    code = Column(String, nullable=False)  # e.g. "REQ-001"
    analysis_id = Column(String, ForeignKey("analyses.id"), nullable=False)
    title = Column(String, nullable=False)
    category = Column(String, nullable=False)
    status = Column(String, nullable=False)
    source_quote = Column(Text, nullable=True)
    evidence_verified = Column(Boolean, nullable=False, default=False)
    evidence_spans_json = Column(Text, nullable=False, default="[]")
    reason = Column(Text, nullable=True)
    decision_note = Column(Text, nullable=True)
    completed = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    resolved_at = Column(DateTime, nullable=True)

    analysis = relationship("Analysis", back_populates="requirements")
    events = relationship("RequirementEvent", back_populates="requirement", cascade="all, delete-orphan")


class RequirementEvent(Base):
    __tablename__ = "requirement_events"

    id = Column(String, primary_key=True, default=lambda: generate_id("evt"))
    requirement_id = Column(String, ForeignKey("requirements.id"), nullable=False)
    previous_status = Column(String, nullable=False)
    status = Column(String, nullable=False)
    previous_note = Column(Text, nullable=True)
    decision_note = Column(Text, nullable=True)
    previous_completed = Column(Boolean, nullable=False)
    completed = Column(Boolean, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    requirement = relationship("Requirement", back_populates="events")


class Question(Base):
    __tablename__ = "questions"

    id = Column(String, primary_key=True, default=lambda: generate_id("qdb"))
    code = Column(String, nullable=False)  # e.g. "Q-001"
    analysis_id = Column(String, ForeignKey("analyses.id"), nullable=False)
    requirement_code = Column(String, nullable=False)
    question = Column(Text, nullable=False)
    priority = Column(String, nullable=False)

    analysis = relationship("Analysis", back_populates="questions")
    reply = relationship("QuestionReply", back_populates="question", uselist=False, cascade="all, delete-orphan")


class QuestionReply(Base):
    __tablename__ = "question_replies"

    id = Column(String, primary_key=True, default=lambda: generate_id("reply"))
    question_id = Column(String, ForeignKey("questions.id"), nullable=False, unique=True)
    content = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="unchecked")
    explanation = Column(Text, nullable=True)
    source_quote = Column(Text, nullable=True)
    follow_up = Column(Text, nullable=True)
    model_name = Column(String, nullable=True)
    checked_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    question = relationship("Question", back_populates="reply")


class Brief(Base):
    __tablename__ = "briefs"

    id = Column(String, primary_key=True, default=lambda: generate_id("brf"))
    project_id = Column(String, ForeignKey("projects.id"), nullable=False)
    version_id = Column(String, ForeignKey("request_versions.id"), nullable=True)
    content = Column(Text, nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    project = relationship("Project", back_populates="briefs")


class ScopeComparison(Base):
    __tablename__ = "scope_comparisons"

    id = Column(String, primary_key=True, default=lambda: generate_id("cmp"))
    project_id = Column(String, ForeignKey("projects.id"), nullable=False)
    old_version_id = Column(String, ForeignKey("request_versions.id"), nullable=False)
    new_version_id = Column(String, ForeignKey("request_versions.id"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="comparisons")
    changes = relationship("ScopeChange", back_populates="comparison", cascade="all, delete-orphan")


class ScopeChange(Base):
    __tablename__ = "scope_changes"

    id = Column(String, primary_key=True, default=lambda: generate_id("chg"))
    comparison_id = Column(String, ForeignKey("scope_comparisons.id"), nullable=False)
    old_requirement_id = Column(String, nullable=True)  # e.g. "REQ-001"
    new_requirement_id = Column(String, nullable=True)  # e.g. "REQ-002"
    title = Column(String, nullable=False)
    category = Column(String, nullable=True)
    change_type = Column(String, nullable=False)
    old_evidence = Column(Text, nullable=True)
    new_evidence = Column(Text, nullable=True)
    explanation = Column(Text, nullable=True)
    impact_note = Column(Text, nullable=True)

    comparison = relationship("ScopeComparison", back_populates="changes")
