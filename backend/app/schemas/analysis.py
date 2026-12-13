from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

RequirementStatus = Literal["confirmed", "unclear", "missing", "out_of_scope"]
LLMRequirementStatus = Literal["confirmed", "unclear", "missing"]
ProjectReadiness = Literal["draft", "review", "ready"]
RequirementCategory = Literal[
    "objective",
    "feature",
    "constraint",
    "deadline",
    "responsibility",
    "other",
]
QuestionPriority = Literal["high", "medium", "low"]
ChangeType = Literal["added", "modified", "unchanged", "no_longer_mentioned", "needs_review"]


# --- API Input Schemas ---

class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


class ProjectOut(BaseModel):
    id: str
    name: str


class DeleteOut(BaseModel):
    deleted: bool
    id: str


class BriefGenerateIn(BaseModel):
    version_id: Optional[str] = None


class BriefUpdateIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=100000)
    expected_version: Optional[int] = Field(default=None, ge=1)
    expected_updated_at: Optional[datetime] = None


class BriefOut(BaseModel):
    id: str
    project_id: str
    version_id: Optional[str] = None
    content: str
    version: int = 1
    updated_at: datetime


class VersionCreate(BaseModel):
    original_text: str = Field(..., min_length=5, max_length=50000)


class ParsedDocumentOut(BaseModel):
    filename: str
    file_type: Literal["pdf", "docx", "md", "txt"]
    char_count: int
    extracted_text: str


class VersionOut(BaseModel):
    id: str
    project_id: str
    version_number: int
    original_text: str


class ProjectDetailOut(BaseModel):
    id: str
    name: str
    created_at: datetime
    versions: list[VersionOut] = Field(default_factory=list)


class AnalyzeRequestIn(BaseModel):
    force_reanalysis: bool = False
    confirm_reset: bool = False


class RequirementUpdateIn(BaseModel):
    status: Optional[RequirementStatus] = None
    decision_note: Optional[str] = Field(default=None, max_length=5000)
    deliverable_checked: Optional[bool] = None
    expected_brief_version: Optional[int] = Field(default=None, ge=1)


class QuestionUpdateIn(BaseModel):
    answer: Optional[str] = Field(default=None, max_length=5000)
    confirm_requirement: bool = False
    decision_note: Optional[str] = Field(default=None, max_length=5000)
    expected_brief_version: Optional[int] = Field(default=None, ge=1)


# --- Frozen API Output Schemas (Member 2 & 3 Contract) ---

class EvidenceSpan(BaseModel):
    quote: str
    start: Optional[int] = None
    end: Optional[int] = None
    verified: bool
    multiple_matches: bool = False


class RequirementOut(BaseModel):
    id: str = Field(..., examples=["REQ-001"])
    db_id: Optional[str] = None
    title: str
    category: RequirementCategory
    status: RequirementStatus
    source_quote: Optional[str] = None
    evidence_verified: bool
    evidence_spans: list[EvidenceSpan] = Field(default_factory=list)
    reason: Optional[str] = None
    decision_note: Optional[str] = None
    resolved_at: Optional[datetime] = None
    manually_confirmed: bool = False
    deliverable_eligible: bool = False
    deliverable_checked: bool = False


class QuestionOut(BaseModel):
    id: str = Field(..., examples=["Q-001"])
    db_id: Optional[str] = None
    requirement_id: str
    question: str
    priority: QuestionPriority
    answer: Optional[str] = None
    answered_at: Optional[datetime] = None


class AnalysisSummary(BaseModel):
    confirmed: int
    unclear: int
    missing: int
    out_of_scope: int = 0
    unverified_quotes: int


class AnalysisResponse(BaseModel):
    analysis_id: str
    project_id: str
    version_id: str
    status: Literal["completed", "partial"]
    readiness: ProjectReadiness = "review"
    project_name: Optional[str] = None
    summary: AnalysisSummary
    requirements: list[RequirementOut]
    questions: list[QuestionOut]


class RequirementResolutionOut(BaseModel):
    requirement: RequirementOut
    analysis_id: str
    summary: AnalysisSummary
    readiness: ProjectReadiness
    brief: Optional[BriefOut] = None


class QuestionAnswerOut(BaseModel):
    question: QuestionOut
    analysis_id: str
    requirement: Optional[RequirementOut] = None
    summary: Optional[AnalysisSummary] = None
    readiness: Optional[ProjectReadiness] = None
    brief: Optional[BriefOut] = None


# --- Internal LLM Structured Output Schemas ---

class LLMRequirementItem(BaseModel):
    title: str = Field(
        description="Concise requirement title or missing project decision."
    )
    category: RequirementCategory = Field(
        description="Category of the requirement."
    )
    status: LLMRequirementStatus = Field(
        description="confirmed if explicitly stated and clear; unclear if vague or contradictory; missing if omitted."
    )
    source_quote: Optional[str] = Field(
        description="Exact verbatim substring copied from the client request for confirmed/unclear items, or null if missing."
    )
    reason: Optional[str] = Field(
        description="Why this item is unclear or missing, or null if confirmed."
    )


class LLMQuestionItem(BaseModel):
    requirement_index: int = Field(
        description="0-based index of the requirement in the requirements array that this question clarifies."
    )
    question: str = Field(
        description="Specific clarification question to ask the client."
    )
    priority: QuestionPriority = Field(
        description="Priority level based on project risk."
    )


class LLMExtractionResult(BaseModel):
    project_name: Optional[str] = Field(
        description="Inferred project name if present in the text, otherwise null."
    )
    requirements: list[LLMRequirementItem]
    questions: list[LLMQuestionItem]


class LLMStandaloneQuestionItem(BaseModel):
    requirement_id: str = Field(
        description="Exact requirement ID (e.g., REQ-002) from the supplied unresolved items."
    )
    question: str = Field(
        description="Specific, polite clarification question to ask the client."
    )
    priority: QuestionPriority = Field(
        description="Priority level based on project risk."
    )


class LLMQuestionGenerationResult(BaseModel):
    questions: list[LLMStandaloneQuestionItem]


# --- Scope Comparison Schemas (Member 3 / Member 1 Contract) ---

class ComparisonCreate(BaseModel):
    old_version_id: str
    new_version_id: str
    use_llm: bool = True


class ScopeChangeOut(BaseModel):
    id: str
    type: ChangeType
    title: str
    category: Optional[RequirementCategory] = None
    old_requirement_id: Optional[str] = None
    new_requirement_id: Optional[str] = None
    old_evidence: Optional[str] = None
    new_evidence: Optional[str] = None
    explanation: Optional[str] = None
    impact_note: Optional[str] = None


class ComparisonSummary(BaseModel):
    added: int
    modified: int
    unchanged: int
    no_longer_mentioned: int
    needs_review: int


class ComparisonResponse(BaseModel):
    comparison_id: str
    project_id: str
    old_version_id: str
    new_version_id: str
    created_at: datetime
    summary: ComparisonSummary
    changes: list[ScopeChangeOut]


class LLMScopePairVerdict(BaseModel):
    pair_id: str = Field(description="Exact pair_id from the input candidate pair.")
    verdict: Literal["equivalent", "modified", "unrelated"]
    explanation: str = Field(description="Brief explanation of why the pair is equivalent, modified, or unrelated.")


class LLMScopeComparisonResult(BaseModel):
    verdicts: list[LLMScopePairVerdict]


class LLMImpactItem(BaseModel):
    change_key: str = Field(description="Exact change_key from the input.")
    impact_note: str = Field(description="Brief 1-2 sentence advisory impact note without inventing costs or dates.")


class LLMImpactResult(BaseModel):
    impacts: list[LLMImpactItem]


# --- Public Supervisor Share Schemas ---

class ShareLinkOut(BaseModel):
    project_id: str
    is_active: bool
    token: Optional[str] = None
    share_path: Optional[str] = None


class PublicVersionView(BaseModel):
    version_id: str
    version_number: int
    original_text: str
    created_at: datetime
    analysis: Optional[AnalysisResponse] = None
    brief: Optional[BriefOut] = None


class PublicProjectView(BaseModel):
    project_id: str
    name: str
    created_at: datetime
    versions: list[PublicVersionView]
    latest_comparison: Optional[ComparisonResponse] = None