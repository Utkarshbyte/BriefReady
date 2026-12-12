export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "");
  if (configured) return configured;
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "localhost" || host === "127.0.0.1") {
      return "http://127.0.0.1:8000";
    }
    return "";
  }
  return "http://127.0.0.1:8000";
}

export const API_BASE_URL = getApiBaseUrl();

export type BackendRequirementStatus = "confirmed" | "unclear" | "missing" | "out_of_scope";
export type BackendRequirementCategory =
  | "objective"
  | "feature"
  | "constraint"
  | "deadline"
  | "responsibility"
  | "other";
export type BackendQuestionPriority = "high" | "medium" | "low";
export type BackendChangeType =
  | "added"
  | "modified"
  | "unchanged"
  | "no_longer_mentioned"
  | "needs_review";

export interface BackendProjectOut {
  id: string;
  name: string;
}

export interface BackendVersionOut {
  id: string;
  project_id: string;
  version_number: number;
  original_text: string;
}

export interface BackendProjectDetailOut {
  id: string;
  name: string;
  created_at: string;
  versions: BackendVersionOut[];
}

export interface BackendEvidenceSpan {
  quote: string;
  start: number | null;
  end: number | null;
  verified: boolean;
  multiple_matches: boolean;
}

export interface BackendRequirementOut {
  id: string;
  database_id?: string | null;
  title: string;
  category: BackendRequirementCategory;
  status: BackendRequirementStatus;
  source_quote: string | null;
  evidence_verified: boolean;
  evidence_spans: BackendEvidenceSpan[];
  reason: string | null;
  decision_note?: string | null;
  completed?: boolean;
  resolved_at?: string | null;
  history?: RequirementEvent[];
}

export interface RequirementEvent {
  id: string;
  previous_status: BackendRequirementStatus;
  status: BackendRequirementStatus;
  previous_note: string | null;
  decision_note: string | null;
  previous_completed: boolean;
  completed: boolean;
  created_at: string;
}

export interface RequirementPatch {
  status?: BackendRequirementStatus;
  decision_note?: string;
  completed?: boolean;
}

export interface WorkspaceUpdate {
  analysis: BackendAnalysisResponse;
  brief: BackendBriefOut;
}

export interface BackendQuestionOut {
  id: string;
  database_id?: string | null;
  requirement_id: string;
  question: string;
  priority: BackendQuestionPriority;
  reply?: BackendReply | null;
}

export interface BackendReply {
  content: string;
  status: "unchecked" | "answered" | "partially_answered" | "unanswered" | "conflicting";
  explanation: string | null;
  source_quote: string | null;
  follow_up: string | null;
  model_name: string | null;
  checked_at: string | null;
  updated_at: string;
}

function replyPath(analysisId: string, questionId: string) {
  return `/api/analyses/${encodeURIComponent(analysisId)}/questions/${encodeURIComponent(questionId)}/reply`;
}

export interface BackendAnalysisSummary {
  confirmed: number;
  unclear: number;
  missing: number;
  unverified_quotes: number;
}

export interface BackendAnalysisResponse {
  analysis_id: string;
  project_id: string;
  version_id: string;
  status: "completed" | "partial";
  project_name: string | null;
  summary: BackendAnalysisSummary;
  requirements: BackendRequirementOut[];
  questions: BackendQuestionOut[];
}

export interface BackendBriefOut {
  id: string;
  project_id: string;
  version_id: string | null;
  content: string;
  updated_at: string;
}

export interface BackendScopeChangeOut {
  id: string;
  type: BackendChangeType;
  title: string;
  category: BackendRequirementCategory | null;
  old_requirement_id: string | null;
  new_requirement_id: string | null;
  old_evidence: string | null;
  new_evidence: string | null;
  explanation: string | null;
  impact_note: string | null;
}

export interface BackendComparisonSummary {
  added: number;
  modified: number;
  unchanged: number;
  no_longer_mentioned: number;
  needs_review: number;
}

export interface BackendComparisonResponse {
  comparison_id: string;
  project_id: string;
  old_version_id: string;
  new_version_id: string;
  created_at: string;
  summary: BackendComparisonSummary;
  changes: BackendScopeChangeOut[];
}

export interface BackendDiagnostics {
  backend: string;
  database: {
    ok: boolean;
    dialect: string;
    error: string | null;
  };
  gemini: {
    configured: boolean;
    model: string;
    fallback_models: string[];
  };
}

export interface BackendGeminiTestResult {
  ok: boolean;
  model: string;
  latency_ms: number;
  reply?: string;
  error?: string;
}

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code: string | undefined;
    try {
      const body = await response.json();
      const err = body?.detail?.error ?? body?.error;
      if (err?.message) message = err.message;
      if (err?.code) code = err.code;
    } catch {
      // Ignore JSON parse errors on error bodies.
    }
    throw new ApiError(message, response.status, code);
  }

  return (await response.json()) as T;
}

export const api = {
  patchRequirement(id: string, patch: RequirementPatch): Promise<WorkspaceUpdate> {
    return request(`/api/requirements/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) });
  },

  saveQuestionReply(id: string, content: string): Promise<BackendQuestionOut> {
    return request(`/api/questions/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ content }) });
  },
  getReply(analysisId: string, questionId: string): Promise<BackendReply | null> {
    return request(replyPath(analysisId, questionId));
  },

  saveReply(analysisId: string, questionId: string, content: string): Promise<BackendReply> {
    return request(replyPath(analysisId, questionId), { method: "PUT", body: JSON.stringify({ content }) });
  },

  checkReply(analysisId: string, questionId: string, content: string): Promise<BackendReply> {
    return request(`${replyPath(analysisId, questionId)}/check`, { method: "POST", body: JSON.stringify({ content }) });
  },
  async checkHealth(): Promise<boolean> {
    try {
      const res = await fetch(`${getApiBaseUrl()}/health`);
      if (!res.ok) return false;
      const data = await res.json();
      return data?.status === "ok";
    } catch {
      return false;
    }
  },

  listProjects(): Promise<BackendProjectOut[]> {
    return request<BackendProjectOut[]>("/api/projects");
  },

  getProject(projectId: string): Promise<BackendProjectDetailOut> {
    return request<BackendProjectDetailOut>(`/api/projects/${encodeURIComponent(projectId)}`);
  },

  createProject(name: string): Promise<BackendProjectOut> {
    return request<BackendProjectOut>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  },

  deleteProject(projectId: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "DELETE",
    });
  },

  createVersion(projectId: string, originalText: string): Promise<BackendVersionOut> {
    return request<BackendVersionOut>(`/api/projects/${encodeURIComponent(projectId)}/versions`, {
      method: "POST",
      body: JSON.stringify({ original_text: originalText }),
    });
  },

  analyzeVersion(versionId: string, forceReanalysis = false): Promise<BackendAnalysisResponse> {
    return request<BackendAnalysisResponse>(`/api/versions/${encodeURIComponent(versionId)}/analyze`, {
      method: "POST",
      body: JSON.stringify({ force_reanalysis: forceReanalysis }),
    });
  },

  getLatestAnalysis(versionId: string): Promise<BackendAnalysisResponse> {
    return request<BackendAnalysisResponse>(`/api/versions/${encodeURIComponent(versionId)}/analysis`);
  },

  regenerateQuestions(analysisId: string): Promise<BackendQuestionOut[]> {
    return request<BackendQuestionOut[]>(`/api/analyses/${encodeURIComponent(analysisId)}/questions`, {
      method: "POST",
    });
  },

  generateBrief(projectId: string, versionId?: string): Promise<BackendBriefOut> {
    return request<BackendBriefOut>(`/api/projects/${encodeURIComponent(projectId)}/brief`, {
      method: "POST",
      body: JSON.stringify(versionId ? { version_id: versionId } : {}),
    });
  },

  getLatestBrief(projectId: string, versionId?: string): Promise<BackendBriefOut> {
    return request<BackendBriefOut>(`/api/projects/${encodeURIComponent(projectId)}/brief${versionId ? `?version_id=${encodeURIComponent(versionId)}` : ""}`);
  },

  updateBrief(briefId: string, content: string): Promise<BackendBriefOut> {
    return request<BackendBriefOut>(`/api/briefs/${encodeURIComponent(briefId)}`, {
      method: "PATCH",
      body: JSON.stringify({ content }),
    });
  },

  compareVersions(
    projectId: string,
    oldVersionId: string,
    newVersionId: string,
    useLlm = true,
  ): Promise<BackendComparisonResponse> {
    return request<BackendComparisonResponse>(`/api/projects/${encodeURIComponent(projectId)}/comparisons`, {
      method: "POST",
      body: JSON.stringify({
        old_version_id: oldVersionId,
        new_version_id: newVersionId,
        use_llm: useLlm,
      }),
    });
  },

  listComparisons(projectId: string): Promise<BackendComparisonResponse[]> {
    return request<BackendComparisonResponse[]>(`/api/projects/${encodeURIComponent(projectId)}/comparisons`);
  },

  getDiagnostics(): Promise<BackendDiagnostics> {
    return request<BackendDiagnostics>("/api/diagnostics");
  },

  testGemini(): Promise<BackendGeminiTestResult> {
    return request<BackendGeminiTestResult>("/api/diagnostics/gemini", {
      method: "POST",
    });
  },
};
