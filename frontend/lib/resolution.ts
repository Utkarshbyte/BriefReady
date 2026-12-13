import { merge } from "node-diff3";
import type { Resolution, ResolutionResult } from "./api";
import { defaultBrief, type Project, type Version } from "./review";

export function mergeBrief(base: string, draft: string, incoming: string) {
  if (base === draft || draft === incoming) return incoming;
  if (base === incoming) return draft;
  // Appending notes next to the last managed bullet is common. Keep both additions.
  if (base && draft.startsWith(base + "\n")) return incoming + draft.slice(base.length);
  if (base && draft.endsWith("\n" + base)) return draft.slice(0, -base.length) + incoming;
  return merge(draft.split("\n"), base.split("\n"), incoming.split("\n"), {
    label: { a: "Your draft", b: "Updated brief" },
  }).result.join("\n");
}

export function withDraft(project: Project, old: Version, next: Version): Version {
  if (old.draft === undefined) return next;
  const incoming = next.brief ?? defaultBrief(project, next);
  const draft = mergeBrief(old.brief ?? defaultBrief(project, old), old.draft, incoming);
  return { ...next, draft: draft === incoming ? undefined : draft };
}

export function applyResolution(project: Project, v: Version, change: Resolution, result?: ResolutionResult): Version {
  const { requirement: req, question, brief } = result ?? {};
  if (project.source === "backend" && (!result || result.analysis_id !== v.analysisId ||
      (change.kind === "questions" ? question?.db_id : req?.db_id) !== change.id ||
      (brief && (brief.project_id !== project.id || brief.version_id !== v.versionId ||
        (v.briefId && brief.id !== v.briefId) || brief.version < (v.briefVersion ?? 0))))) {
    throw new Error("This version has changed. Refresh before editing again.");
  }
  const checked = new Set(v.checked);
  const items = v.items.map(item => {
    if (result) {
      if (!req || item.dbId !== req.db_id || item.id !== req.id) return item;
      if (req.deliverable_checked) checked.add(item.id);
      else checked.delete(item.id);
      return { ...item, status: req.status, note: req.decision_note ?? undefined, deliverable: req.deliverable_eligible };
    }
    if (item.id !== change.id) return item;
    if (change.kind === "questions") {
      const answer = change.answer ?? undefined;
      return change.confirm_requirement
        ? { ...item, answer, status: "confirmed" as const, note: change.decision_note || answer }
        : { ...item, answer };
    }
    const status = change.status ?? item.status;
    if (status !== "confirmed" || change.deliverable_checked === false) checked.delete(item.id);
    else if (change.deliverable_checked) checked.add(item.id);
    return { ...item, status, note: change.decision_note === undefined ? item.note : change.decision_note ?? undefined };
  });
  const next: Version = {
    ...v, items, checked: [...checked],
    questions: v.questions?.map(q => question && q.db_id === question.db_id ? question : q),
    unverifiedQuotes: result?.summary?.unverified_quotes ?? v.unverifiedQuotes,
  };
  if (brief) {
    next.brief = brief.content;
    next.briefId = brief.id;
    next.briefVersion = brief.version;
  } else if (!result && v.brief !== undefined) {
    next.brief = mergeBrief(defaultBrief(project, v), v.brief, defaultBrief(project, next));
  }
  return withDraft(project, v, next);
}
