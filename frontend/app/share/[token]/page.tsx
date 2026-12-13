"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  api,
  type BackendPublicProjectView,
  type BriefExportFormat,
} from "../../../lib/api";
import {
  clientQuestions,
  defaultBrief,
  downloadBlob,
  labels,
  mapAnalysisToVersion,
  mapBackendComparison,
  quoteRange,
  reviewStatuses,
  summary,
  type Project,
  type Version,
} from "../../../lib/review";
import { BriefForgeLoader } from "../../../components/BriefForgeLoader";
import { Badge, Button, Icon, type Filter } from "../../../components/views";

type PublicTab = "review" | "brief" | "questions" | "compare";

export default function PublicSharePage() {
  const params = useParams<{ token: string }>();
  const token = typeof params?.token === "string" ? params.token : "";

  const [data, setData] = useState<BackendPublicProjectView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [versionIdx, setVersionIdx] = useState(0);
  const [tab, setTab] = useState<PublicTab>("review");
  const [filter, setFilter] = useState<Filter>("all");
  const [selectedId, setSelectedId] = useState("");
  const [exporting, setExporting] = useState<BriefExportFormat | null>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!token) return;
    let active = true;
    setLoading(true);
    setError("");
    api
      .getPublicProject(token)
      .then(res => {
        if (!active) return;
        setData(res);
        setVersionIdx(Math.max(0, res.versions.length - 1));
      })
      .catch(err => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "This share link is invalid or has been revoked.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function handleExport(format: BriefExportFormat, versionId?: string) {
    if (!token || exporting !== null) return;
    setExporting(format);
    setNotice("");
    try {
      const { blob, filename } = await api.exportPublicBrief(token, format, versionId);
      downloadBlob(filename, blob);
      setNotice(`Downloaded ${format.toUpperCase()} brief.`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : `Could not export ${format.toUpperCase()}.`);
    } finally {
      setExporting(null);
    }
  }

  if (loading) {
    return (
      <main className="content" style={{ maxWidth: 1120, margin: "48px auto", padding: "0 20px" }}>
        <BriefForgeLoader expectedSeconds={3} label="Loading shared project…" />
      </main>
    );
  }

  if (error || !data) {
    return (
      <main className="content" style={{ maxWidth: 680, margin: "64px auto", padding: "0 20px" }}>
        <section className="panel">
          <div className="panel-head">
            <div>
              <h1>Share link unavailable</h1>
              <p>This supervisor link may have expired or been revoked by the project owner.</p>
            </div>
          </div>
          <div className="panel-body">
            <p className="form-error" role="alert">{error || "Project not found."}</p>
            <div className="actions">
              <Link href="/" className="btn primary">
                Open BriefReady
              </Link>
            </div>
          </div>
        </section>
      </main>
    );
  }

  const mappedVersions: Version[] = data.versions.map(v =>
    v.analysis
      ? mapAnalysisToVersion(v.original_text, v.analysis, v.version_number, v.brief)
      : {
          source: v.original_text,
          items: [],
          engine: "remote",
          versionId: v.version_id,
          versionNumber: v.version_number,
          brief: v.brief?.content,
        },
  );

  const activeVersion = mappedVersions[versionIdx] ?? mappedVersions[0];
  const pseudoProject: Project = {
    id: data.project_id,
    name: data.name,
    client: "Read-only supervisor view",
    tone: "green",
    versions: mappedVersions,
    updated: new Date(data.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" }),
    source: "backend",
  };

  const counts = activeVersion ? summary(activeVersion) : { confirmed: 0, unclear: 0, missing: 0, out_of_scope: 0 };
  const items = activeVersion
    ? activeVersion.items.filter(item => filter === "all" || item.status === filter)
    : [];
  const selected = activeVersion?.items.find(item => item.id === selectedId);
  const range = activeVersion ? quoteRange(activeVersion, selected) : null;
  const questions = activeVersion ? clientQuestions(activeVersion) : [];
  const briefText =
    activeVersion?.brief ?? (activeVersion ? defaultBrief(pseudoProject, activeVersion) : "");
  const comparisonChanges = data.latest_comparison ? mapBackendComparison(data.latest_comparison) : [];

  return (
    <main className="content" style={{ maxWidth: 1180, margin: "0 auto", padding: "28px 20px 64px" }}>
      <header className="page-head">
        <div>
          <div className="title-line">
            <h1>{data.name}</h1>
            <Badge status="version">Supervisor view (read-only)</Badge>
          </div>
          <p>
            Shared project snapshot · {mappedVersions.length}{" "}
            {mappedVersions.length === 1 ? "version" : "versions"}
          </p>
        </div>
        <div className="actions">
          <Button
            icon="file"
            disabled={exporting !== null || !activeVersion?.analysisId}
            onClick={() => void handleExport("pdf", activeVersion?.versionId)}
          >
            {exporting === "pdf" ? "Exporting…" : "Export PDF"}
          </Button>
          <Button
            icon="file"
            disabled={exporting !== null || !activeVersion?.analysisId}
            onClick={() => void handleExport("docx", activeVersion?.versionId)}
          >
            {exporting === "docx" ? "Exporting…" : "Export DOCX"}
          </Button>
          <Button
            icon="file"
            disabled={exporting !== null || !activeVersion?.analysisId}
            onClick={() => void handleExport("md", activeVersion?.versionId)}
          >
            {exporting === "md" ? "Exporting…" : "Export .md"}
          </Button>
          <Link href="/" className="btn subtle">
            BriefReady Home
          </Link>
        </div>
      </header>

      {notice && (
        <p className="form-note" role="status" style={{ marginBottom: 16 }}>
          {notice}
        </p>
      )}

      {mappedVersions.length > 1 && (
        <div className="compare-controls" style={{ marginBottom: 16 }}>
          <label>
            Viewing{" "}
            <select
              className="select"
              value={versionIdx}
              onChange={e => {
                setVersionIdx(Number(e.target.value));
                setSelectedId("");
              }}
            >
              {mappedVersions.map((v, i) => (
                <option key={v.versionId ?? i} value={i}>
                  v{v.versionNumber ?? i + 1}
                  {i === mappedVersions.length - 1 ? " · Latest" : ""}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      <div className="metrics" aria-label="Scope summary" style={{ marginBottom: 20 }}>
        <div className="metric">
          <span className="tile teal"><Icon name="check" /></span>
          <div><strong>{counts.confirmed}</strong><small>Confirmed</small></div>
        </div>
        <div className="metric">
          <span className="tile amber"><Icon name="question" /></span>
          <div><strong>{counts.unclear}</strong><small>Unclear</small></div>
        </div>
        <div className="metric">
          <span className="tile lav"><Icon name="clock" /></span>
          <div><strong>{counts.missing}</strong><small>Missing</small></div>
        </div>
      </div>

      <div className="tabs" aria-label="Shared project sections" style={{ marginBottom: 16 }}>
        <button
          type="button"
          className={"tab " + (tab === "review" ? "active" : "")}
          onClick={() => setTab("review")}
        >
          Requirements & Evidence
        </button>
        <button
          type="button"
          className={"tab " + (tab === "brief" ? "active" : "")}
          onClick={() => setTab("brief")}
        >
          Project Brief
        </button>
        <button
          type="button"
          className={"tab " + (tab === "questions" ? "active" : "")}
          onClick={() => setTab("questions")}
        >
          Clarification Questions ({questions.length})
        </button>
        {data.latest_comparison && (
          <button
            type="button"
            className={"tab " + (tab === "compare" ? "active" : "")}
            onClick={() => setTab("compare")}
          >
            Scope Changes ({comparisonChanges.length})
          </button>
        )}
      </div>

      {tab === "review" && activeVersion && (
        <div className="work-grid">
          <section className="panel" aria-labelledby="pub-review-title">
            <div className="panel-head">
              <div>
                <h2 id="pub-review-title">Requirements</h2>
                <p>Select any item to highlight its verbatim quote in the client request.</p>
              </div>
            </div>
            <div className="panel-body">
              <div className="filters" aria-label="Filter requirements">
                {(["all", ...reviewStatuses] as Filter[]).map(key => (
                  <button
                    key={key}
                    type="button"
                    className="filter"
                    aria-pressed={key === filter}
                    onClick={() => {
                      setFilter(key);
                      setSelectedId("");
                    }}
                  >
                    {key === "all" ? "All" : labels[key]}{" "}
                    <span>{key === "all" ? activeVersion.items.length : counts[key]}</span>
                  </button>
                ))}
              </div>
              {items.length ? (
                items.map(item => {
                  const linked = Boolean(activeVersion && quoteRange(activeVersion, item) !== null);
                  const body = (
                    <>
                      <span className="req-head">
                        <strong>{item.title}</strong>
                        <Badge status={item.status} />
                      </span>
                      <span className="muted">{item.detail}</span>
                      {linked && <span className="quote-caption">“{item.quote}”</span>}
                    </>
                  );
                  return linked ? (
                    <button
                      key={item.id}
                      type="button"
                      className={"requirement " + (selectedId === item.id ? "selected" : "")}
                      data-quote=""
                      onClick={() => setSelectedId(item.id)}
                      aria-pressed={selectedId === item.id}
                    >
                      {body}
                    </button>
                  ) : (
                    <div key={item.id} className="requirement">
                      {body}
                    </div>
                  );
                })
              ) : (
                <p className="empty">No items in this category.</p>
              )}
            </div>
          </section>

          <aside className="panel source" aria-labelledby="pub-source-title">
            <div className="panel-head">
              <div>
                <h2 id="pub-source-title">Original request</h2>
                <p>Client wording</p>
              </div>
              <Badge status="version">v{activeVersion.versionNumber ?? versionIdx + 1}</Badge>
            </div>
            <div className="panel-body source-text" tabIndex={0}>
              {range ? (
                <>
                  {activeVersion.source.slice(0, range.start)}
                  <mark>{activeVersion.source.slice(range.start, range.end)}</mark>
                  {activeVersion.source.slice(range.end)}
                </>
              ) : (
                activeVersion.source
              )}
            </div>
            <div className="source-note">
              {range
                ? `Highlighted evidence for ${selected?.title}.`
                : "Select a requirement with a source quote to inspect its evidence."}
            </div>
          </aside>
        </div>
      )}

      {tab === "brief" && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Generated Scope Brief</h2>
              <p>Read-only brief snapshot for this version.</p>
            </div>
          </div>
          <div className="panel-body">
            <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: 0, lineHeight: 1.6 }}>
              {briefText}
            </pre>
          </div>
        </section>
      )}

      {tab === "questions" && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Clarification Questions</h2>
              <p>Open questions surfaced for the client.</p>
            </div>
          </div>
          <div className="panel-body">
            {questions.length ? (
              questions.map(q => (
                <div className="question" key={q.questionId ?? q.id}>
                  <Badge status={q.priority ?? q.status} />
                  <span>{q.question}</span>
                </div>
              ))
            ) : (
              <p className="empty">No open clarification questions for this version.</p>
            )}
          </div>
        </section>
      )}

      {tab === "compare" && data.latest_comparison && (
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Latest Scope Comparison</h2>
              <p>{comparisonChanges.length} tracked scope items between versions.</p>
            </div>
          </div>
          <div className="panel-body">
            <div className="diff-cards">
              {comparisonChanges.map(row => (
                <article className={"diff-card " + row.kind} key={row.id}>
                  <div className="diff-card-head">
                    <strong>{row.after?.title ?? row.before?.title ?? "Scope item"}</strong>
                    <Badge status={row.kind} />
                  </div>
                  {(row.explanation || row.impactNote) && (
                    <p className="diff-card-note">
                      {row.explanation}
                      {row.impactNote ? ` Impact: ${row.impactNote}` : ""}
                    </p>
                  )}
                </article>
              ))}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
