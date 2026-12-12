from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

ExtractedRequirementStatus = Literal["confirmed", "unclear", "missing"]
RequirementStatus = Literal["confirmed", "unclear", "missing", "out_of_scope"]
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


class BriefOut(BaseModel):
    id: str
    project_id: str
    version_id: Optional[str] = None
    content: str
    updated_at: datetime


class VersionCreate(BaseModel):
    original_text: str = Field(..., min_length=5, max_length=30000)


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


# --- Frozen API Output Schemas (Member 2 & 3 Contract) ---

class EvidenceSpan(BaseModel):
    quote: str
    start: Optional[int] = None
    end: Optional[int] = None
    verified: bool
    multiple_matches: bool = False


class RequirementEventOut(BaseModel):
    id: str
    previous_status: RequirementStatus
    status: RequirementStatus
    previous_note: Optional[str] = None
    decision_note: Optional[str] = None
    previous_completed: bool
    completed: bool
    created_at: datetime


class RequirementPatch(BaseModel):
    status: Optional[RequirementStatus] = None
    decision_note: Optional[str] = Field(default=None, max_length=5000)
    completed: Optional[bool] = None


class RequirementOut(BaseModel):
    id: str = Field(..., examples=["REQ-001"])
    database_id: Optional[str] = None
    title: str
    category: RequirementCategory
    status: RequirementStatus
    source_quote: Optional[str] = None
    evidence_verified: bool
    evidence_spans: list[EvidenceSpan] = Field(default_factory=list)
    reason: Optional[str] = None
    decision_note: Optional[str] = None
    completed: bool = False
    resolved_at: Optional[datetime] = None
    history: list[RequirementEventOut] = Field(default_factory=list)


ReplyStatus = Literal["unchecked", "answered", "partially_answered", "unanswered", "conflicting"]


class ReplyIn(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)


class ReplyOut(BaseModel):
    content: str
    status: ReplyStatus
    explanation: Optional[str] = None
    source_quote: Optional[str] = None
    follow_up: Optional[str] = None
    model_name: Optional[str] = None
    checked_at: Optional[datetime] = None
    updated_at: datetime


class LLMReplyAssessment(BaseModel):
    status: Literal["answered", "partially_answered", "unanswered", "conflicting"]
    explanation: str = Field(..., min_length=1, max_length=2000)
    source_quote: Optional[str] = Field(default=None, max_length=10000, description="Exact quote from the pasted reply supporting the assessment, or null.")
    follow_up: Optional[str] = Field(default=None, max_length=2000)


class QuestionOut(BaseModel):
    id: str = Field(..., examples=["Q-001"])
    database_id: Optional[str] = None
    requirement_id: str
    question: str
    priority: QuestionPriority
    reply: Optional[ReplyOut] = None


class AnalysisSummary(BaseModel):
    confirmed: int
    unclear: int
    missing: int
    unverified_quotes: int
    out_of_scope: int = 0


class AnalysisResponse(BaseModel):
    analysis_id: str
    project_id: str
    version_id: str
    status: Literal["completed", "partial"]
    project_name: Optional[str] = None
    summary: AnalysisSummary
    requirements: list[RequirementOut]
    questions: list[QuestionOut]
    readiness: Literal["draft", "review", "ready"] = "draft"


class WorkspaceUpdateOut(BaseModel):
    analysis: AnalysisResponse
    brief: BriefOut


# --- Internal LLM Structured Output Schemas ---

class LLMRequirementItem(BaseModel):
    title: str = Field(
        description="Concise requirement title or missing project decision."
    )
    category: RequirementCategory = Field(
        description="Category of the requirement."
    )
    status: ExtractedRequirementStatus = Field(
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
