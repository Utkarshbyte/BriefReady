import {
  api, ApiError, type BackendQuestionOut,
  type BackendAnalysisResponse,
  type BackendBriefOut,
  type BackendChangeType,
  type BackendComparisonResponse,
  type BackendProjectDetailOut,
  type BackendQuestionPriority,
  type BackendRequirementCategory,
} from "./api";
import { samples } from "./samples";

export const reviewStatuses = ["confirmed", "unclear", "missing", "out_of_scope"] as const;
export type ReviewStatus = typeof reviewStatuses[number];
export type DiffKind =
  | "added"
  | "changed"
  | "removed"
  | "unchanged"
  | "no_longer_mentioned"
  | "needs_review";
export type ProjectStatus = "draft" | "review" | "ready";
export const labels: Record<
  ReviewStatus | DiffKind | ProjectStatus | "version" | BackendQuestionPriority,
  string
> = {
  confirmed: "Confirmed",
  unclear: "Unclear",
  missing: "Missing",
  out_of_scope: "Out of scope",
  added: "Added",
  changed: "Modified",
  removed: "Removed",
  unchanged: "Unchanged",
  no_longer_mentioned: "No longer mentioned",
  needs_review: "Needs review",
  draft: "Draft",
  review: "Needs review",
  ready: "Ready",
  version: "Version",
  high: "High priority",
  medium: "Medium priority",
  low: "Low priority",
};

export interface Requirement {
  dbId?: string;
  note?: string;
  questionDbId?: string;
  answer?: string;
  id: string;
  title: string;
  detail: string;
  status: ReviewStatus;
  category?: BackendRequirementCategory;
  quote?: string;
  start?: number;
  end?: number;
  evidenceVerified?: boolean;
  multipleMatches?: boolean;
  question?: string;
  questionId?: string;
  priority?: BackendQuestionPriority;
  deliverable?: boolean;
}

export interface Version {
  questions?: BackendQuestionOut[];
  briefVersion?: number;
  draft?: string;
  source: string;
  items: Requirement[];
  engine?: "local" | "remote";
  checked?: string[];
  brief?: string;
  versionId?: string;
  versionNumber?: number;
  analysisId?: string;
  briefId?: string;
  unverifiedQuotes?: number;
}

export interface Project {
  id: string;
  name: string;
  client: string;
  tone: string;
  versions: Version[];
  updated: string;
  isDemo?: boolean;
  pinned?: boolean;
  source?: "backend" | "local";
}

const storageKey = "briefready.frontend.v1";

export function readProjects(): Project[] {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) || "null");
    if (Array.isArray(value) && value.every(project => project.versions?.length)) {
      const local = value.filter(project => project.source !== "backend");
      if (local.length) return local;
    }
  } catch {
    // A restricted browser can still run the demo in memory.
  }
  return samples;
}

export function saveProjects(projects: Project[]) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(projects));
    return true;
  } catch {
    return false;
  }
}

export function summary(version: Version) {
  const counts = { confirmed: 0, unclear: 0, missing: 0, out_of_scope: 0 };
  for (const item of version.items) counts[item.status]++;
  return counts;
}

export function projectStatus(version: Version): ProjectStatus {
  const count = summary(version);
  if (!version.items.length) return "draft";
  return count.unclear || count.missing ? "review" : "ready";
}

export function quoteRange(version: Version, item?: Requirement) {
  const quote = item?.quote;
  if (!quote) return null;
  const suggested = item.start;
  const start = suggested !== undefined && suggested >= 0 && version.source.slice(suggested, suggested + quote.length) === quote
    ? suggested
    : version.source.indexOf(quote);
  return start < 0 ? null : { start, end: start + quote.length };
}

export function defaultBrief(project: Project, version: Version) {
  const known = version.items.filter(item => item.status === "confirmed");
  const open = version.items.filter(item => item.status === "missing" || item.status === "unclear");
  return [
    project.name, "", "Confirmed scope",
    ...(known.length ? known.map(item => "• " + (item.note ? item.title + " - " + item.note : item.detail)) : ["To be confirmed"]),
    "", "To be confirmed",
    ...(open.length ? open.map(item => "• " + item.title) : ["No open items in this review."]),
    ...version.items.filter(i => i.status === "out_of_scope").map(i => "Out of scope - " + i.title + (i.note ? " - " + i.note : "")),
    ...clientQuestions(version).filter(q => q.answer).map(q => q.question + " - " + q.answer),
  ].join("\n");
}

export function clientQuestions(version: Version) {
  const priorityRank: Record<BackendQuestionPriority, number> = { high: 3, medium: 2, low: 1 };
  return version.items
    .flatMap((item): Requirement[] => version.questions
      ? version.questions.filter(q => q.requirement_id === item.id).map(q => ({
          ...item, question: q.question, priority: q.priority, questionDbId: q.db_id ?? undefined,
          questionId: q.id, answer: q.answer ?? undefined,
        }))
      : item.question ? [item] : [])
    .sort((a, b) => {
      const rankDiff = (b.priority ? priorityRank[b.priority] : 0) - (a.priority ? priorityRank[a.priority] : 0);
      if (rankDiff !== 0) return rankDiff;
      return Number(b.status === "missing") - Number(a.status === "missing");
    });
}

export function formatClientReply(projectName: string, versionNumber: number, items: Requirement[]): string {
  const lines = [
    `Hi team,`,
    ``,
    `Thanks for sending over the request for ${projectName} (v${versionNumber}). Before we lock in the scope, could you clarify a few quick points?`,
    ``,
  ];
  items.forEach((item, index) => {
    const tag = item.priority ? `[${item.priority.toUpperCase()}] ` : "";
    lines.push(`${index + 1}. ${tag}${item.question}`);
  });
  lines.push(``, `Once we have these confirmed, we'll finalize the project brief.`);
  return lines.join("\n");
}

export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function downloadMarkdown(filename: string, content: string) {
  downloadBlob(filename, new Blob([content], { type: "text/markdown;charset=utf-8" }));
}

function escapeMdCell(value: string): string {
  return value.replace(/\r?\n/g, " ").replace(/\|/g, "\\|").trim() || "-";
}

export function buildStructuredExportMarkdown(
  project: Project,
  version: Version,
  versionNumber: number,
  briefText: string,
): string {
  const counts = summary(version);
  const questions = clientQuestions(version);
  const verifiedCount = version.items.filter(item => item.evidenceVerified).length;

  const lines: string[] = [
    `# ${project.name} - Client Scope Brief`,
    ``,
    `- **Version:** v${versionNumber}`,
    `- **Summary:** ${counts.confirmed} confirmed · ${counts.unclear} unclear · ${counts.missing} missing · ${counts.out_of_scope} out of scope · ${verifiedCount} verified quotes`,
    ``,
    `---`,
    ``,
    `## Finalized Brief`,
    ``,
    briefText.trim(),
    ``,
    `---`,
    ``,
    `## Verified Requirements Table`,
    ``,
    `| ID | Requirement | Category | Status | Evidence & Verification |`,
    `| --- | --- | --- | --- | --- |`,
  ];

  if (version.items.length) {
    for (const item of version.items) {
      const range = quoteRange(version, item);
      const evidence =
        item.status === "missing"
          ? `Missing${item.detail ? ` - ${item.detail}` : ""}`
          : item.quote
            ? `${range ? `Verified [${range.start}:${range.end}]` : "Unverified"}: "${item.quote}"`
            : item.detail;
      lines.push(
        `| ${escapeMdCell(item.id)} | ${escapeMdCell(item.title)} | ${escapeMdCell(item.category ?? "other")} | ${escapeMdCell(item.status.toUpperCase())} | ${escapeMdCell(evidence)} |`,
      );
    }
  } else {
    lines.push(`| - | No requirements extracted yet. | - | - | - |`);
  }

  lines.push(``, `---`, ``, `## Open Client Questions`, ``);
  if (questions.length) {
    lines.push(`| ID | Priority | Requirement | Clarification Question |`, `| --- | --- | --- | --- |`);
    questions.forEach((item, idx) => {
      const qId = item.questionId ?? `Q-${String(idx + 1).padStart(3, "0")}`;
      const priority = (item.priority ?? "medium").toUpperCase();
      lines.push(
        `| ${escapeMdCell(qId)} | ${escapeMdCell(priority)} | ${escapeMdCell(item.id)} | ${escapeMdCell(item.question ?? "")} |`,
      );
    });
  } else {
    lines.push(`No open client questions for this version.`);
  }

  return lines.join("\n") + "\n";
}

export interface ParsedClientDocument {
  filename: string;
  fileType: string;
  charCount: number;
  extractedText: string;
}

const CLIENT_TEXT_EXTENSIONS = new Set([".md", ".markdown", ".txt"]);
const ALL_DOC_EXTENSIONS = new Set([".pdf", ".docx", ".md", ".markdown", ".txt"]);

export async function parseClientDocumentFile(
  file: File,
  options: { backendOnline: boolean; isAuthenticated: boolean },
): Promise<ParsedClientDocument> {
  const name = file.name || "document";
  const dot = name.lastIndexOf(".");
  const ext = dot >= 0 ? name.slice(dot).toLowerCase() : "";

  if (!ALL_DOC_EXTENSIONS.has(ext)) {
    throw new Error(`Unsupported file "${name}". Upload a .pdf, .docx, .md, or .txt file.`);
  }

  if (options.backendOnline && options.isAuthenticated) {
    const parsed = await api.parseDocument(file);
    return {
      filename: parsed.filename,
      fileType: parsed.file_type,
      charCount: parsed.char_count,
      extractedText: parsed.extracted_text,
    };
  }

  if (CLIENT_TEXT_EXTENSIONS.has(ext)) {
    const raw = await file.text();
    const normalized = raw.replace(/\r\n?/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
    if (normalized.length < 5) {
      throw new Error("The uploaded file does not contain enough readable text.");
    }
    if (normalized.length > 50000) {
      throw new Error("Document exceeds the 50,000-character limit.");
    }
    return {
      filename: name,
      fileType: ext === ".txt" ? "txt" : "md",
      charCount: normalized.length,
      extractedText: normalized,
    };
  }

  throw new Error(
    "Log in or click Demo (top right) to parse .pdf and .docx files on the backend, or upload a .md / .txt file.",
  );
}

export interface ScopeChange {
  id: string;
  kind: DiffKind;
  before?: Pick<Requirement, "title" | "detail" | "status"> | { title: string; detail: string; status?: undefined };
  after?: Pick<Requirement, "title" | "detail" | "status"> | { title: string; detail: string; status?: undefined };
  explanation?: string | null;
  impactNote?: string | null;
  category?: BackendRequirementCategory | null;
}

export function diffVersions(before: Version, after: Version): ScopeChange[] {
  const previous = new Map(before.items.map(item => [item.id, item]));
  const next = new Set(after.items.map(item => item.id));
  const changes: ScopeChange[] = [];
  for (const item of after.items) {
    const old = previous.get(item.id);
    if (!old) changes.push({ id: item.id, kind: "added", after: item });
    else if (old.detail !== item.detail || old.status !== item.status || old.title !== item.title) {
      changes.push({ id: item.id, kind: "changed", before: old, after: item });
    }
  }
  for (const item of before.items) {
    if (!next.has(item.id)) changes.push({ id: item.id, kind: "removed", before: item });
  }
  if (!changes.length && before.source !== after.source) {
    changes.push({
      id: "source",
      kind: "changed",
      before: { title: "Original request", detail: before.source },
      after: { title: "Revised request", detail: after.source },
    });
  }
  return changes;
}

function mapChangeType(type: BackendChangeType): DiffKind {
  if (type === "modified") return "changed";
  return type;
}

export function mapBackendComparison(comparison: BackendComparisonResponse): ScopeChange[] {
  return comparison.changes.map(change => {
    const kind = mapChangeType(change.type);
    const hasOld = Boolean(change.old_requirement_id || change.old_evidence);
    const hasNew = Boolean(change.new_requirement_id || change.new_evidence);

    return {
      id: change.id,
      kind,
      category: change.category,
      explanation: change.explanation,
      impactNote: change.impact_note,
      before:
        hasOld || kind === "no_longer_mentioned" || kind === "unchanged" || kind === "changed" || kind === "needs_review"
          ? {
              title: change.title,
              detail: change.old_evidence ? `“${change.old_evidence}”` : "Referenced in earlier version",
            }
          : undefined,
      after:
        hasNew || kind === "added" || kind === "unchanged" || kind === "changed" || kind === "needs_review"
          ? {
              title: change.title,
              detail: change.new_evidence ? `“${change.new_evidence}”` : "Referenced in revised version",
            }
          : undefined,
    };
  });
}

export function mapAnalysisToVersion(
  source: string,
  analysis: BackendAnalysisResponse,
  versionNumber?: number,
  brief?: BackendBriefOut | null,
): Version {

  const items: Requirement[] = analysis.requirements.map(req => {
    const primarySpan = req.evidence_spans.find(span => span.verified) ?? req.evidence_spans[0];
    const hasMultiple = req.evidence_spans.some(span => span.multiple_matches);
    const detail =
      req.reason ??
      (req.status === "confirmed"
        ? `Confirmed ${req.category} from client request.`
        : "Requires clarification.");

    return {
      id: req.id,
      title: req.title,
      detail,
      status: req.status,
      category: req.category,
      quote: req.source_quote ?? undefined,
      start: primarySpan?.start ?? undefined,
      end: primarySpan?.end ?? undefined,
      evidenceVerified: req.evidence_verified,
      multipleMatches: hasMultiple,
      dbId: req.db_id ?? undefined,
      note: req.decision_note ?? undefined,
      deliverable: req.deliverable_eligible,
    };
  });

  return {
    source,
    items,
    engine: "remote",
    versionId: analysis.version_id,
    versionNumber,
    analysisId: analysis.analysis_id,
    brief: brief?.content,
    briefId: brief?.id,
    briefVersion: brief?.version,
    questions: analysis.questions,
    checked: analysis.requirements.filter(r => r.deliverable_checked).map(r => r.id),
    unverifiedQuotes: analysis.summary.unverified_quotes,
  };
}

const tones = ["green", "amber", "lav"] as const;

export function mapBackendProject(
  detail: BackendProjectDetailOut,
  analyses: Record<string, BackendAnalysisResponse>,
  brief?: BackendBriefOut | null,
  indexHint = 0,
): Project {
  const versions: Version[] = detail.versions.map(v => {
    const analysis = analyses[v.id];
    const versionBrief = brief && brief.version_id === v.id ? brief : null;
    if (analysis) {
      return mapAnalysisToVersion(v.original_text, analysis, v.version_number, versionBrief);
    }
    return {
      source: v.original_text,
      items: [],
      engine: "remote",
      versionId: v.id,
      versionNumber: v.version_number,
    };
  });

  return {
    id: detail.id,
    name: detail.name,
    client: `${versions.length} ${versions.length === 1 ? "version" : "versions"} · Gemini API`,
    tone: tones[indexHint % tones.length],
    versions,
    updated: new Date(detail.created_at).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    }),
    source: "backend",
  };
}

export async function loadVersion(projectId: string, v: Version): Promise<Version> {
  const analysis = await api.getLatestAnalysis(v.versionId!);
  let brief;
  try {
    brief = await api.getLatestBrief(projectId, v.versionId);
  } catch (error) {
    if (!(error instanceof ApiError && error.code === "BRIEF_NOT_FOUND")) throw error;
  }
  if (analysis.project_id !== projectId || analysis.version_id !== v.versionId ||
      (brief && (brief.project_id !== projectId || brief.version_id !== v.versionId))) {
    throw new Error("Unexpected project version. Refresh and try again.");
  }
  return mapAnalysisToVersion(v.source, analysis, v.versionNumber, brief);
}

export async function hydrateBackendProjects(): Promise<Project[]> {
  return Promise.all((await api.listProjects()).map(async (item, index) => {
    const detail = await api.getProject(item.id);
    const project = mapBackendProject(detail, {}, null, index);
    project.versions = await Promise.all(project.versions.map(async v => {
      try {
        return await loadVersion(item.id, v);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return v;
        throw error;
      }
    }));
    return project;
  }));
}

export async function createAndAnalyzeBackendProject(name: string, source: string): Promise<Project> {
  const created = await api.createProject(name);
  try {
    const version = await api.createVersion(created.id, source);
    const analysis = await api.analyzeVersion(version.id);
    const brief = await api.generateBrief(created.id, version.id);
    const detail = await api.getProject(created.id);
    return mapBackendProject(detail, { [version.id]: analysis }, brief, 0);
  } catch (err) {
    // Roll back empty project if version creation or initial analysis fails.
    await api.deleteProject(created.id).catch(() => {});
    throw err;
  }
}

export async function addAndAnalyzeBackendRevision(projectId: string, source: string): Promise<Project> {
  const version = await api.createVersion(projectId, source);
  const analysis = await api.analyzeVersion(version.id);
  const brief = await api.generateBrief(projectId, version.id);
  const detail = await api.getProject(projectId);
  const analyses: Record<string, BackendAnalysisResponse> = { [version.id]: analysis };
  await Promise.all(
    detail.versions.map(async v => {
      if (v.id === version.id) return;
      try {
        analyses[v.id] = await api.getLatestAnalysis(v.id);
      } catch {
        // Ignore unanalyzed historical versions.
      }
    }),
  );
  return mapBackendProject(detail, analyses, brief, 0);
}

export async function analyzeSampleProjectWithGemini(sampleProject: Project): Promise<Project> {
  const [first, ...rest] = sampleProject.versions;
  if (!first) throw new Error("Sample project has no source text.");
  let hydrated = await createAndAnalyzeBackendProject(sampleProject.name, first.source);
  for (const rev of rest) {
    hydrated = await addAndAnalyzeBackendRevision(hydrated.id, rev.source);
  }
  return hydrated;
}

// Local fallback review provider when backend is offline.
export const reviewProvider: { review(source: string): Promise<Version> } = {
  async review(source) {
    const lines = source.split(/(?<=[.!?])\s+|\r?\n+/).map(line => line.trim()).filter(Boolean);
    const items: Requirement[] = [];
    const vague = /\b(modern|simple|asap|quickly|ideally|soon|user.friendly|something like)\b/i;
    const explicit = /^(?:please (?:add|create|build|include|provide)|we(?:'ll|’ll| will) (?:send|provide|supply)|(?:launch|publish) on)\s/i;
    const candidates = lines.filter(line => vague.test(line) || explicit.test(line));
    for (const [index, line] of candidates.entries()) {
      const match = line.match(vague);
      if (match) {
        items.push({ id: `unclear-${index}`, title: `Clarify “${match[0]}”`, detail: "The wording leaves room for interpretation.", status: "unclear", quote: line, question: `What would “${match[0]}” mean for this project in concrete terms?` });
      } else {
        items.push({ id: `requirement-${index}`, title: "Explicit request", detail: line, status: "confirmed", quote: line, deliverable: /^please/i.test(line) });
      }
    }
    if (!items.some(item => item.status === "confirmed")) {
      items.push({ id: "scope", title: "Deliverables to confirm", detail: "The local review found no explicit deliverables it could confirm.", status: "missing", question: "What specific pages, features or deliverables should be included?" });
    }
    if (!items.some(item => item.status === "confirmed" && /^(launch|publish) on\b/i.test(item.quote || ""))) {
      items.push({ id: "date", title: "Launch date to confirm", detail: "Confirm the exact launch date with the client.", status: "missing", question: "What is the exact launch date, and is it fixed?" });
    }
    return { source, items, engine: "local" };
  },
};
