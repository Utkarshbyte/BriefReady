"use client";

import { useId, useState } from "react";
import type { RequirementPatch } from "../lib/api";
import type { Requirement, ReviewStatus } from "../lib/review";
import { labels } from "../lib/review";

export function RequirementDecision({ item, disabled, onResolve }: {
  item: Requirement;
  disabled: boolean;
  onResolve?: (id: string, patch: RequirementPatch) => Promise<void>;
}) {
  const id = useId();
  const [note, setNote] = useState(item.decisionNote ?? "");
  const [status, setStatus] = useState<ReviewStatus>(item.status === "missing" || item.status === "unclear" ? "confirmed" : item.status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    if (!item.databaseId || !onResolve || busy) return;
    setBusy(true); setError("");
    try { await onResolve(item.databaseId, { status, decision_note: note }); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not save the decision. Your note is retained."); }
    finally { setBusy(false); }
  }
  return <div className="requirement-decision">
    {item.decisionNote && <p><strong>Current decision:</strong> {item.decisionNote}</p>}
    <details>
      <summary>Resolve requirement / view decision history</summary>
      {!onResolve || !item.databaseId ? <p className="muted">Analyze this project with the connected backend to save decisions and checklist progress across devices.</p> : <>
        <div className="field"><label htmlFor={`${id}-status`}>Requirement status</label>
          <select id={`${id}-status`} className="select" value={status} disabled={disabled || busy} onChange={e => setStatus(e.target.value as ReviewStatus)}>
            {(["confirmed", "out_of_scope", "unclear", "missing"] as ReviewStatus[]).map(s => <option key={s} value={s}>{labels[s]}</option>)}
          </select>
        </div>
        <div className="field"><label htmlFor={`${id}-note`}>Decision note</label>
          <textarea id={`${id}-note`} rows={3} maxLength={5000} value={note} disabled={disabled || busy}
            placeholder="Record the client’s agreed answer or why this is out of scope…" onChange={e => setNote(e.target.value)} />
        </div>
        <button type="button" className="btn primary" disabled={disabled || busy || ((status === "confirmed" || status === "out_of_scope") && !note.trim())} onClick={() => void save()}>{busy ? "Saving…" : "Save decision"}</button>
      </>}
      {error && <p className="form-error" role="alert">{error}</p>}
      <ol className="decision-history">{item.history?.map(event => <li key={event.id}>
        <time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time>
        <p>{labels[event.previous_status]} → {labels[event.status]} · Deliverable {event.completed ? "complete" : "incomplete"}</p>
        {event.decision_note && <p>{event.decision_note}</p>}
      </li>)}</ol>
      {!item.history?.length && <p className="muted">No workspace decisions recorded yet.</p>}
    </details>
  </div>;
}
