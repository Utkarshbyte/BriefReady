"use client";

import { useEffect, useId, useState } from "react";
import { api, type BackendReply } from "../lib/api";

const statusLabels: Record<BackendReply["status"], string> = {
  unchecked: "Not checked",
  answered: "Answered",
  partially_answered: "Partially answered",
  unanswered: "Unanswered",
  conflicting: "Conflicting",
};

export function ClientReply({ storageKey, analysisId, questionId, questionDatabaseId, initialReply, online, onSaved }: {
  storageKey: string;
  analysisId?: string;
  questionId?: string;
  questionDatabaseId?: string;
  initialReply?: BackendReply | null;
  online: boolean;
  onSaved?: () => Promise<void>;
}) {
  const id = useId();
  const [content, setContent] = useState(initialReply?.content ?? "");
  const [assessment, setAssessment] = useState<BackendReply | null>(initialReply ?? null);
  const [busy, setBusy] = useState<"saving" | "checking" | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [storageError, setStorageError] = useState(false);
  const canCheck = Boolean(analysisId && questionId && online);
  const currentAssessment = assessment?.content === content ? assessment : null;

  useEffect(() => {
    let active = true;
    let draft: string | null = null;
    try { draft = localStorage.getItem(storageKey); } catch { setStorageError(true); }
    setContent(draft ?? initialReply?.content ?? "");
    async function load() {
      if (analysisId && questionId && online) {
        try {
          const saved = await api.getReply(analysisId, questionId);
          if (!active) return;
          setAssessment(saved);
          // A locally retained, unsent edit takes precedence over an older server reply.
          if (draft === null) {
            setContent(saved?.content ?? "");
          }
        } catch {
          if (active) setError("Could not load the saved reply. Your local draft is still available.");
        }
      }
      if (active) setLoading(false);
    }
    void load();
    return () => { active = false; };
  }, [storageKey, analysisId, questionId, online, initialReply]);

  function remember(value: string) {
    setContent(value);
    setNotice("");
    setError("");
    try { localStorage.setItem(storageKey, value); setStorageError(false); }
    catch { setStorageError(true); }
  }

  async function submit(check: boolean) {
    if (!analysisId || !questionId || !content.trim() || busy) return;
    setBusy(check ? "checking" : "saving");
    setError("");
    setNotice("");
    try {
      const saved = check
        ? await api.checkReply(analysisId, questionId, content)
        : questionDatabaseId ? (await api.saveQuestionReply(questionDatabaseId, content)).reply! : await api.saveReply(analysisId, questionId, content);
      setAssessment(saved);
      setNotice(check ? "Reply checked. Review Gemini’s assessment below." : "Reply saved. Check with Gemini to assess it.");
      // The server is now the source for this saved reply on future visits.
      try { localStorage.removeItem(storageKey); } catch { setStorageError(true); }
      if (onSaved) {
        try { await onSaved(); }
        catch { setError("Reply saved, but the workspace could not refresh. Reload to see the latest brief."); }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save or check the reply. Your text is kept here; try again.");
    } finally { setBusy(null); }
  }

  return <div className="client-reply">
    <label htmlFor={id}>Client’s reply</label>
    <textarea id={id} value={content} maxLength={10000} rows={3} disabled={loading || Boolean(busy)}
      onChange={event => remember(event.target.value)} placeholder="Paste the client’s answer to this question…" />
    <div className="actions">
      <button type="button" className="btn subtle" disabled={!canCheck || loading || Boolean(busy) || !content.trim()} onClick={() => void submit(false)}>
        {busy === "saving" ? "Saving…" : "Save reply"}
      </button>
      <button type="button" className="btn primary" disabled={!canCheck || loading || Boolean(busy) || !content.trim()} onClick={() => void submit(true)}>
        {busy === "checking" ? "Checking with Gemini…" : "Check with Gemini"}
      </button>
    </div>
    {!canCheck && <p className="muted">Replies can be drafted here. A connected backend and a Gemini-analyzed project are needed to check them.</p>}
    {storageError && <p className="form-error" role="alert">Browser draft storage is unavailable. Keep a copy of your reply before leaving this page.</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <p className="muted" role="status">{notice || (content !== assessment?.content && content ? "Reply changed or not checked. Previous assessments do not apply to this text." : "")}</p>
    {currentAssessment && currentAssessment.status !== "unchecked" && <div className={`reply-assessment reply-${currentAssessment.status}`}>
      <strong>{statusLabels[currentAssessment.status]}</strong>
      <p>{currentAssessment.explanation}</p>
      {currentAssessment.source_quote && <blockquote>“{currentAssessment.source_quote}”</blockquote>}
      {currentAssessment.follow_up && <p><strong>Follow-up:</strong> {currentAssessment.follow_up}</p>}
      <small>AI assessment — review before acting. Your requirements and brief have not been changed.</small>
    </div>}
  </div>;
}
