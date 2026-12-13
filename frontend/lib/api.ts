export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "");
  if (configured) return configured;
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "localhost" || host === "127.0.0.1") {
      return `http://${host}:8000`;
    }
    return "";
  }
  return "http://localhost:8000";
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
  db_id?: string | null;
  decision_note?: string | null;
  deliverable_eligible: boolean;
  deliverable_checked: boolean;
  manually_confirmed: boolean;
  resolved_at?: string | null;
  id: string;
  title: string;
  category: BackendRequirementCategory;
  status: BackendRequirementStatus;
  source_quote: string | null;
  evidence_verified: boolean;
  evidence_spans: BackendEvidenceSpan[];
  reason: string | null;
}

export interface BackendQuestionOut {
  db_id?: string | null;
  answer?: string | null;
  answered_at?: string | null;
  id: string;
  requirement_id: string;
  question: string;
  priority: BackendQuestionPriority;
}

export interface BackendAnalysisSummary {
  confirmed: number;
  unclear: number;
  missing: number;
  out_of_scope: number;
  unverified_quotes: number;
}

export interface BackendAnalysisResponse {
  readiness: "ready" | "review" | "draft";
  analysis_id: string;
  project_id: string;
  version_id: string;
  status: "completed" | "partial";
  project_name: string | null;
  summary: BackendAnalysisSummary;
  requirements: BackendRequirementOut[];
  questions: BackendQuestionOut[];
}

export type Resolution =
  | { kind: "requirements"; id: string; status?: BackendRequirementStatus; decision_note?: string | null; deliverable_checked?: boolean }
  | { kind: "questions"; id: string; answer: string | null; confirm_requirement?: boolean; decision_note?: string };

export interface ResolutionResult {
  analysis_id: string;
  requirement?: BackendRequirementOut | null;
  question?: BackendQuestionOut;
  summary?: BackendAnalysisSummary | null;
  readiness?: BackendAnalysisResponse["readiness"] | null;
  brief?: BackendBriefOut | null;
}

export interface BackendBriefOut {
  version: number;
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

export interface BackendUserOut {
  id: string;
  email: string;
  created_at: string;
}

export interface BackendAuthResponse {
  user: BackendUserOut;
  access_token: string;
  token_type: string;
}

export interface BackendGeminiTestResult {
  ok: boolean;
  model: string;
  latency_ms: number;
  reply?: string;
  error?: string;
}

export interface BackendParsedDocumentOut {
  filename: string;
  file_type: "pdf" | "docx" | "md" | "txt";
  char_count: number;
  extracted_text: string;
}

export type BriefExportFormat = "pdf" | "docx" | "md";

export interface BackendShareLinkOut {
  project_id: string;
  is_active: boolean;
  token: string | null;
  share_path: string | null;
}

export interface BackendPublicVersionView {
  version_id: string;
  version_number: number;
  original_text: string;
  created_at: string;
  analysis: BackendAnalysisResponse | null;
  brief: BackendBriefOut | null;
}

export interface BackendPublicProjectView {
  project_id: string;
  name: string;
  created_at: string;
  versions: BackendPublicVersionView[];
  latest_comparison: BackendComparisonResponse | null;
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

let memoryAccessToken: string | null = null;

async function requestRaw(path: string, init?: RequestInit): Promise<Response> {
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  if (memoryAccessToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${memoryAccessToken}`;
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code: string | undefined;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        message = String(body.detail[0].msg);
      } else {
        const err = body?.detail?.error ?? body?.error;
        if (err?.message) message = err.message;
        if (err?.code) code = err.code;
      }
    } catch {
      // Ignore JSON parse errors on error bodies.
    }
    throw new ApiError(message, response.status, code);
  }

  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await requestRaw(path, init);
  return (await response.json()) as T;
}

function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null;
  const match = header.match(/filename\*?=(?:UTF-8''|"?)([^";\n]+)"?/i);
  if (!match?.[1]) return null;
  try {
    return decodeURIComponent(match[1].replace(/"/g, "").trim());
  } catch {
    return match[1].replace(/"/g, "").trim();
  }
}

export const api = {
  async register(email: string, password: string): Promise<BackendAuthResponse> {
    const data = await request<BackendAuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    memoryAccessToken = data.access_token;
    return data;
  },

  async login(email: string, password: string): Promise<BackendAuthResponse> {
    const data = await request<BackendAuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    memoryAccessToken = data.access_token;
    return data;
  },

  async demoLogin(): Promise<BackendAuthResponse> {
    const data = await request<BackendAuthResponse>("/api/auth/demo", {
      method: "POST",
    });
    memoryAccessToken = data.access_token;
    return data;
  },

  async logout(): Promise<void> {
    try {
      await request<{ logged_out: boolean }>("/api/auth/logout", {
        method: "POST",
      });
    } finally {
      memoryAccessToken = null;
    }
  },

  getMe(): Promise<BackendUserOut> {
    return request<BackendUserOut>("/api/auth/me");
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

  parseDocument(file: File): Promise<BackendParsedDocumentOut> {
    const formData = new FormData();
    formData.append("file", file);
    return request<BackendParsedDocumentOut>("/api/documents/parse", {
      method: "POST",
      body: formData,
    });
  },

  uploadVersion(projectId: string, file: File): Promise<BackendVersionOut> {
    const formData = new FormData();
    formData.append("file", file);
    return request<BackendVersionOut>(`/api/projects/${encodeURIComponent(projectId)}/versions/upload`, {
      method: "POST",
      body: formData,
    });
  },

  async exportBrief(
    projectId: string,
    format: BriefExportFormat,
    versionId?: string,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = new URLSearchParams({ format });
    if (versionId) params.set("version_id", versionId);
    const response = await requestRaw(
      `/api/projects/${encodeURIComponent(projectId)}/export?${params.toString()}`,
    );
    const blob = await response.blob();
    const filename =
      parseContentDispositionFilename(response.headers.get("Content-Disposition")) ??
      `brief.${format}`;
    return { blob, filename };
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
    return request<BackendBriefOut>(`/api/projects/${encodeURIComponent(projectId)}/brief` + (versionId ? "?version_id=" + encodeURIComponent(versionId) : ""));
  },

  resolve({kind, id, ...fields}: Resolution, expected_brief_version?: number) {
    return request<ResolutionResult>("/api/" + kind + "/" + encodeURIComponent(id), {
      method: "PATCH",
      body: JSON.stringify({ ...fields, expected_brief_version }),
    });
  },

  updateBrief(briefId: string, content: string, expected_version: number): Promise<BackendBriefOut> {
    return request<BackendBriefOut>(`/api/briefs/${encodeURIComponent(briefId)}`, {
      method: "PATCH",
      body: JSON.stringify({ content, expected_version }),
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

  getProjectShare(projectId: string): Promise<BackendShareLinkOut> {
    return request<BackendShareLinkOut>(`/api/projects/${encodeURIComponent(projectId)}/share`);
  },

  enableProjectShare(projectId: string, regenerate = false): Promise<BackendShareLinkOut> {
    const query = regenerate ? "?regenerate=true" : "";
    return request<BackendShareLinkOut>(`/api/projects/${encodeURIComponent(projectId)}/share${query}`, {
      method: "POST",
    });
  },

  revokeProjectShare(projectId: string): Promise<BackendShareLinkOut> {
    return request<BackendShareLinkOut>(`/api/projects/${encodeURIComponent(projectId)}/share`, {
      method: "DELETE",
    });
  },

  getPublicProject(token: string): Promise<BackendPublicProjectView> {
    return request<BackendPublicProjectView>(`/api/public/projects/${encodeURIComponent(token)}`);
  },

  async exportPublicBrief(
    token: string,
    format: BriefExportFormat,
    versionId?: string,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = new URLSearchParams({ format });
    if (versionId) params.set("version_id", versionId);
    const response = await requestRaw(
      `/api/public/projects/${encodeURIComponent(token)}/export?${params.toString()}`,
    );
    const blob = await response.blob();
    const fallbackName = `briefready-export.${format}`;
    const filename =
      parseContentDispositionFilename(response.headers.get("Content-Disposition")) ?? fallbackName;
    return { blob, filename };
  },
};
