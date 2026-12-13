"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { BriefForgeLoader } from "./BriefForgeLoader";
import { type Resolution, API_BASE_URL, api, type BackendDiagnostics, type BackendGeminiTestResult, type BackendUserOut, type BriefExportFormat } from "../lib/api";
import {
  clientQuestions, defaultBrief, diffVersions, formatClientReply,
  labels, mapBackendComparison, parseClientDocumentFile, projectStatus, quoteRange, reviewStatuses, summary,
} from "../lib/review";
import type { Requirement, Project, ReviewStatus, ScopeChange, Version } from "../lib/review";

export type Filter = "all" | ReviewStatus;
export type WorkspaceTab = "review" | "brief" | "questions";
export const tabLabels: Record<WorkspaceTab,string> = {review:"Review",brief:"Editable brief",questions:"Client questions"};

export function Badge({status,children}: {status:keyof typeof labels; children?: ReactNode}) {
  return <span className={"badge " + status}>{children ?? labels[status]}</span>;
}

export function Icon({name}: {name: string}) {
  if (name === "share") {
    return (
      <span className="icon" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8" />
          <polyline points="16 6 12 2 8 6" />
          <line x1="12" y1="2" x2="12" y2="15" />
        </svg>
      </span>
    );
  }
  const signs: Record<string,string> = {dashboard:"▦",compare:"⇄",settings:"⚙",file:"▤",plus:"+",audit:"◈",check:"✓",clock:"◷",copy:"▢",scope:"◇",next:"›",close:"×",question:"?",star:"☆",pinned:"★"};
  return <span className="icon" aria-hidden="true">{signs[name]}</span>;
}

export function Button({children,onClick,kind="subtle",icon,disabled=false,tourId}: {children:ReactNode;onClick:()=>void;kind?:string;icon?:string;disabled?:boolean;tourId?:string}) {
  return <button type="button" className={"btn " + kind} onClick={onClick} disabled={disabled} data-tour={tourId}>{icon && <Icon name={icon}/>} {children}</button>;
}

function suggestProjectNameFromFilename(filename: string): string {
  const base = filename.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
  if (!base) return "";
  return base.replace(/\b\w/g, char => char.toUpperCase()).slice(0, 80);
}

function DocumentDropzone({
  backendOnline = false,
  isAuthenticated = false,
  disabled = false,
  compact = false,
  onParsed,
  onError,
}: {
  backendOnline?: boolean;
  isAuthenticated?: boolean;
  disabled?: boolean;
  compact?: boolean;
  onParsed: (result: { filename: string; charCount: number; extractedText: string }) => void;
  onError: (message: string) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [parsing, setParsing] = useState(false);
  const [attached, setAttached] = useState<{ filename: string; charCount: number } | null>(null);

  async function processFile(file: File | undefined | null) {
    if (!file || disabled || parsing) return;
    setParsing(true);
    onError("");
    try {
      const parsed = await parseClientDocumentFile(file, { backendOnline, isAuthenticated });
      setAttached({ filename: parsed.filename, charCount: parsed.charCount });
      onParsed({
        filename: parsed.filename,
        charCount: parsed.charCount,
        extractedText: parsed.extractedText,
      });
    } catch (err) {
      setAttached(null);
      onError(err instanceof Error ? err.message : "Could not parse the uploaded document.");
    } finally {
      setParsing(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <div
      className={"upload-dropzone" + (compact ? " compact" : "") + (dragging ? " dragging" : "")}
      onDragOver={event => {
        event.preventDefault();
        if (!disabled && !parsing) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => {
        event.preventDefault();
        setDragging(false);
        void processFile(event.dataTransfer.files?.[0]);
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.docx,.md,.markdown,.txt"
        hidden
        disabled={disabled || parsing}
        onChange={event => {
          void processFile(event.target.files?.[0]);
        }}
      />
      <div className="upload-dropzone-row">
        <button
          type="button"
          className="btn subtle upload-trigger"
          disabled={disabled || parsing}
          onClick={() => inputRef.current?.click()}
        >
          <Icon name="file" />
          {parsing ? "Parsing file…" : "Upload .pdf, .docx, .md"}
        </button>
        <span className="upload-hint">
          {attached ? (
            <span className="upload-chip">
              <strong>{attached.filename}</strong> · {attached.charCount.toLocaleString()} chars
            </span>
          ) : (
            "or drop a client spec file here"
          )}
        </span>
      </div>
    </div>
  );
}

function Metric({value,label,icon,tone="",active=false,onClick}: {value:number;label:string;icon:string;tone?:string;active?:boolean;onClick?:()=>void}) {
  const content = <><span className={"tile " + tone}><Icon name={icon}/></span><div><strong>{value}</strong><small>{label}</small></div></>;
  return onClick ? <button type="button" className={"metric metric-btn" + (active ? " active" : "")} aria-pressed={active} onClick={onClick}>{content}</button> : <div className="metric">{content}</div>;
}

export function ProjectTile({project}:{project:Project}) {
  const initials = project.name.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join("").toUpperCase();
  return <span className={"tile " + project.tone} aria-hidden="true">{initials}</span>;
}

export function Dashboard({projects,sample,backendOnline=false,isAuthenticated=false,onNew,onSample,onOpen,onCompare,onQuestions,onPin,onDelete}:{
  projects:Project[];
  sample:Project;
  backendOnline?:boolean;
  isAuthenticated?:boolean;
  onNew:(request:string, suggestedName?:string)=>void;
  onSample:(target?:Project, filter?:Filter)=>void;
  onOpen:(project:Project)=>void;
  onCompare:()=>void;
  onQuestions:()=>void;
  onPin:(project:Project)=>void;
  onDelete:(project:Project)=>void;
}) {
  const [query,setQuery] = useState("");
  const [request,setRequest] = useState("");
  const [suggestedName,setSuggestedName] = useState("");
  const [uploadError,setUploadError] = useState("");
  const [statusFilter,setStatusFilter] = useState<"all" | "review" | "ready">("all");
  const [pinnedOnly,setPinnedOnly] = useState(false);
  const [layoutMode,setLayoutMode] = useState<"grid" | "list">("grid");
  const search = useRef<HTMLInputElement>(null);
  const intake = useRef<HTMLTextAreaElement>(null);
  const projectsSection = useRef<HTMLElement>(null);
  const matching = projects.filter(project => {
    const matchesQuery = (project.name + " " + project.client).toLowerCase().includes(query.trim().toLowerCase());
    if (!matchesQuery) return false;
    if (pinnedOnly && !project.pinned) return false;
    if (statusFilter === "all") return true;
    return projectStatus(project.versions.at(-1)!) === statusFilter;
  });
  function pickMetric(next: "all" | "review" | "ready") {
    setStatusFilter(current => (current === next && next !== "all" ? "all" : next));
    projectsSection.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const pinnedCount = projects.filter(project => project.pinned).length;

  useEffect(() => {
    function focusSearch(event: KeyboardEvent) {
      const element = event.target as HTMLElement | null;
      if (event.key !== "/" || event.metaKey || event.ctrlKey || element?.closest("input, textarea, [contenteditable=true]") || document.querySelector("dialog[open]")) return;
      event.preventDefault();
      search.current?.focus();
    }
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  return <>
    <section className="dashboard-intro" aria-labelledby="dashboard-title">
      <div className="intro-copy">
        <div className="eyebrow"><Icon name="scope"/> Client brief review</div>
        <h1 id="dashboard-title">Bring scope<br/> <em>into focus.</em></h1>
        <p>Find what’s agreed, what needs a follow-up, and what changed since the last brief.</p>
      </div>
      <form className="intake-card" data-tour="intake-card" onSubmit={event=>{
        event.preventDefault();
        const source = request.trim();
        if (source) onNew(source, suggestedName || undefined);
      }}>
        <label htmlFor="dashboard-request"><span className="tile"><Icon name="file"/></span>Paste or upload a client brief</label>
        <textarea ref={intake} id="dashboard-request" value={request} onChange={event=>setRequest(event.target.value)}
          placeholder="Paste a client’s email, notes, or drop a .pdf, .docx, or .md spec below…" maxLength={50000} required />
        <DocumentDropzone
          compact
          backendOnline={backendOnline}
          isAuthenticated={isAuthenticated}
          onParsed={result => {
            setRequest(result.extractedText);
            setSuggestedName(suggestProjectNameFromFilename(result.filename));
            setUploadError("");
          }}
          onError={setUploadError}
        />
        {uploadError && <p className="form-error" role="alert">{uploadError}</p>}
        <button className="btn primary" type="submit" disabled={!request.trim()}><Icon name="plus"/> Review brief</button>
      </form>
    </section>
    <section className="metrics" aria-label="Project totals">
      <Metric value={projects.length} label="Total projects" icon="scope" active={statusFilter==="all"} onClick={()=>pickMetric("all")}/>
      <Metric value={projects.filter(project=>projectStatus(project.versions.at(-1)!)==="review").length} label="Need review" icon="clock" tone="amber" active={statusFilter==="review"} onClick={()=>pickMetric("review")}/>
      <Metric value={projects.filter(project=>projectStatus(project.versions.at(-1)!)==="ready").length} label="Ready" icon="check" tone="teal" active={statusFilter==="ready"} onClick={()=>pickMetric("ready")}/>
    </section>
    <section ref={projectsSection} className="projects-full" data-tour="projects-section" aria-labelledby="projects-title">
      <div className="section-head ruled-heading">
        <div className="projects-heading-group">
          <h2 id="projects-title">Projects</h2>
          {statusFilter !== "all" && (
            <button type="button" className="filter" onClick={()=>setStatusFilter("all")}>
              {statusFilter === "review" ? "Need review" : "Ready"} ×
            </button>
          )}
        </div>
        <div className="projects-toolbar">
          <button
            type="button"
            className={"filter" + (pinnedOnly ? " active" : "")}
            aria-pressed={pinnedOnly}
            onClick={()=>setPinnedOnly(v=>!v)}
          >
            <Icon name={pinnedOnly ? "pinned" : "star"}/> Pinned{pinnedCount ? ` (${pinnedCount})` : ""}
          </button>
          <button
            type="button"
            className="filter"
            aria-label={`Switch to ${layoutMode === "grid" ? "list" : "card"} view`}
            onClick={()=>setLayoutMode(m => m === "grid" ? "list" : "grid")}
          >
            <Icon name="dashboard"/> {layoutMode === "grid" ? "Cards" : "List"}
          </button>
          <div className="search-wrap"><input className="search" type="search" aria-label="Search projects" placeholder="Search projects" ref={search} value={query} onChange={event=>setQuery(event.target.value)}/><kbd aria-hidden="true">/</kbd></div>
        </div>
      </div>

      {matching.length ? (
        layoutMode === "grid" ? (
          <div className="project-grid">
            {matching.map(project => {
              const latest = project.versions.at(-1)!;
              return (
                <article key={project.id} className={"project-card tone-" + project.tone}>
                  <div className="project-card-glow" aria-hidden="true" />
                  <div className="project-card-top">
                    <div className="project-card-badges">
                      <Badge status="version">v{project.versions.length}</Badge>
                      <Badge status={projectStatus(latest)} />
                    </div>
                    <div className="project-actions">
                      <button type="button" className="pin-button" aria-label={`Pin ${project.name}`} aria-pressed={Boolean(project.pinned)} onClick={()=>onPin(project)}>
                        <Icon name={project.pinned?"pinned":"star"}/>
                      </button>
                      <button type="button" className="delete-button" aria-label={`Delete ${project.name}`} onClick={()=>onDelete(project)}>
                        <Icon name="close"/>
                      </button>
                    </div>
                  </div>
                  <button type="button" className="project-card-body" onClick={()=>onOpen(project)}>
                    <strong>{project.name}</strong>
                    <p>{project.client}</p>
                    <small>{project.updated}</small>
                  </button>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="panel project-list">
            <div className="list-head" aria-hidden="true"><span>Project</span><span>Status</span><span>Version</span><span>Activity</span><span /></div>
            {matching.map(project=><div key={project.id} className="project-entry">
              <button type="button" className="project-row" onClick={()=>onOpen(project)}>
                <span className="project-name"><ProjectTile project={project}/><span><strong>{project.name}</strong><small>{project.client}</small></span></span>
                <Badge status={projectStatus(project.versions.at(-1)!)}/>
                <small className="project-version">v{project.versions.length}</small>
                <small className="project-updated">{project.updated}</small>
              </button>
              <div className="project-actions">
                <button type="button" className="pin-button" aria-label={`Pin ${project.name}`} aria-pressed={Boolean(project.pinned)} onClick={()=>onPin(project)}>
                  <Icon name={project.pinned?"pinned":"star"}/>
                </button>
                <button type="button" className="delete-button" aria-label={`Delete ${project.name}`} onClick={()=>onDelete(project)}>
                  <Icon name="close"/>
                </button>
              </div>
            </div>)}
          </div>
        )
      ) : (
        <div className="panel"><p className="empty">{pinnedOnly ? "No pinned projects match your filter." : `No projects match “${query.trim()}”.`}</p></div>
      )}
    </section>
  </>;
}

function VersionOptions({project}:{project:Project}) {
  return project.versions.map((_,index)=><option key={index} value={index}>v{index+1}{index===project.versions.length-1 ? " · Latest" : ""}</option>);
}

function SourcePanel({version,index,selected}:{version:Version;index:number;selected?:Version["items"][number]}) {
  const range = quoteRange(version,selected);
  const highlight = useRef<HTMLElement>(null);
  useEffect(()=>{
    const mark = highlight.current;
    if (!mark) return;
    const rect = mark.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > window.innerHeight) {
      mark.scrollIntoView({block:"center",behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
    }
  },[selected]);
  return <aside className="panel source" data-tour="workspace-source" aria-labelledby="source-title">
    <div className="panel-head"><div><h2 id="source-title">Original request</h2><p>Client wording</p></div><Badge status="version">v{index+1}</Badge></div>
    <div className="panel-body source-text" id="source-text" tabIndex={0}>
      {range ? <>{version.source.slice(0,range.start)}<mark ref={highlight}>{version.source.slice(range.start,range.end)}</mark>{version.source.slice(range.end)}</> : version.source}
    </div>
    <div className="source-note" aria-live="polite">{range ? `Highlighted evidence for ${selected?.title}.` : "Select a requirement with a source quote to see the client’s wording."}</div>
  </aside>;
}

type EditProps = {
  item: Requirement;
  disabled: boolean;
  remote: boolean;
  onResolve: (change: Resolution) => Promise<boolean>;
};

function Decision({item, disabled, remote, onResolve}: EditProps) {
  const [draft, setDraft] = useState<string>();
  const note = draft ?? item.note ?? "";
  const id = remote ? item.dbId : item.id;
  const open = item.status === "missing" || item.status === "unclear";
  async function save(status?: ReviewStatus) {
    if (!id) return;
    if (await onResolve({kind: "requirements", id, status, decision_note: note.trim() || null})) setDraft(undefined);
  }
  return <details className="resolution">
    <summary>{open ? "Resolve" : "Review decision"}</summary>
    <label className="field">Decision note
      <textarea disabled={disabled || !id} rows={2} maxLength={5000} value={note}
        placeholder={open ? "Required to confirm this requirement" : "Record the decision"}
        onChange={event => setDraft(event.target.value)}/>
    </label>
    <div className="actions">
      {open && <Button kind="primary" disabled={disabled || !id || !note.trim()} onClick={()=>save("confirmed")}>Confirm</Button>}
      {!open && <>
        <Button disabled={disabled || !id} onClick={()=>save("unclear")}>Reopen as unclear</Button>
        <Button disabled={disabled || !id} onClick={()=>save("missing")}>Reopen as missing</Button>
      </>}
      {item.status !== "out_of_scope" && <Button disabled={disabled || !id} onClick={()=>save("out_of_scope")}>Out of scope</Button>}
      <Button disabled={disabled || !id || note.trim() === (item.note ?? "")} onClick={()=>save()}>Save note</Button>
    </div>
  </details>;
}

function Answer({item, disabled, remote, onResolve}: EditProps) {
  const [draft, setDraft] = useState<string>();
  const answer = draft ?? item.answer ?? "";
  const id = remote ? item.questionDbId : item.id;
  const open = item.status === "missing" || item.status === "unclear";
  async function save(confirm = false, clear = false) {
    if (!id) return;
    if (await onResolve({kind: "questions", id, answer: clear ? null : answer.trim(),
      confirm_requirement: confirm, decision_note: confirm ? answer.trim() : undefined})) setDraft(undefined);
  }
  return <div className="resolution answer">
    <div className="actions"><Badge status={item.priority ?? item.status}/><strong>{item.title}</strong>{item.answer && <Badge status="confirmed">Answered</Badge>}</div>
    <label className="field">{item.question}
      <textarea rows={2} disabled={disabled || !id} maxLength={5000} placeholder="Client answer"
        value={answer} onChange={event=>setDraft(event.target.value)}/>
    </label>
    <div className="actions">
      <Button disabled={disabled || !id || !answer.trim() || answer.trim() === item.answer} onClick={()=>save()}>Save answer</Button>
      {open && <Button kind="primary" disabled={disabled || !id || !answer.trim()} onClick={()=>save(true)}>Save &amp; Confirm</Button>}
      {item.answer && <Button disabled={disabled || !id} onClick={()=>save(false,true)}>Clear answer</Button>}
    </div>
    {open && <small className="muted">Save &amp; Confirm uses this answer as the decision note for the whole requirement.</small>}
  </div>;
}

export function Workspace({project,index,tab,initialFilter,exportingFormat=null,onTab,onVersion,onRevision,onCompare,onAudit,onShare,onDelete,onAnalyzeSample,onSaveBrief,onExport,onRegenerateQuestions,onResolve,onDraft,saving,onCopy}:{
  project:Project;
  index:number;
  tab:WorkspaceTab;
  initialFilter:Filter;
  exportingFormat?:BriefExportFormat | null;
  onTab:(tab:WorkspaceTab)=>void;
  onVersion:(version:number)=>void;
  onRevision:()=>void;
  onCompare:()=>void;
  onAudit:()=>void;
  onShare?:()=>void;
  onDelete:()=>void;
  onAnalyzeSample?:()=>Promise<void>;
  onSaveBrief:(value:string)=>void;
  onExport:(format:BriefExportFormat, draftBrief?:string)=>Promise<void>;
  onRegenerateQuestions?:()=>Promise<void>;
  onResolve: EditProps["onResolve"];
  onDraft:(value:string)=>void;
  saving:boolean;
  onCopy:(value:string,label:string)=>void;
}) {
  const version = project.versions[index];
  const [filter,setFilter] = useState<Filter>(initialFilter);
  const [selectedId,setSelectedId] = useState("");
  const brief = version.draft ?? version.brief ?? defaultBrief(project,version);
  const conflict = /^(<<<<<<< Your draft|>>>>>>> Updated brief)$/m.test(brief);
  const disabled = saving || exportingFormat !== null;
  const remote = project.source === "backend";
  const edit = {onResolve, disabled, remote};
  const [regenerating,setRegenerating] = useState(false);
  const [analyzingSample,setAnalyzingSample] = useState(false);
  const counts = summary(version);
  const items = version.items.filter(item=>filter==="all" || item.status===filter);
  const selected = version.items.find(item=>item.id===selectedId);
  const deliverables = version.items.filter(item=>item.status==="confirmed" && item.deliverable!==false);
  const questions = clientQuestions(version);
  const pending = questions.filter(q => !q.answer && (q.status === "unclear" || q.status === "missing"));

  async function runSampleGemini() {
    if (!onAnalyzeSample || analyzingSample) return;
    setAnalyzingSample(true);
    try {
      await onAnalyzeSample();
    } finally {
      setAnalyzingSample(false);
    }
  }

  async function regenerate() {
    if (!onRegenerateQuestions || regenerating) return;
    setRegenerating(true);
    try {
      await onRegenerateQuestions();
    } finally {
      setRegenerating(false);
    }
  }

  return <>
    <div className="page-head">
      <div><div className="title-line"><h1>{project.name}</h1><Badge status={projectStatus(version)}/></div><p>{project.client}</p></div>
      <div className="actions" data-tour="workspace-actions">{onAnalyzeSample && <Button kind="primary" icon="audit" onClick={runSampleGemini}>{analyzingSample ? "Analyzing…" : "Analyze with Gemini"}</Button>}<Button onClick={onAudit} icon="audit">Transparency</Button><Button onClick={onDelete} icon="close">Delete</Button><Button onClick={onRevision} kind={onAnalyzeSample ? "subtle" : "primary"} icon="plus" tourId="workspace-revision">Add revision</Button>{onShare && <Button onClick={onShare} icon="share" tourId="workspace-share">Share</Button>}</div>
    </div>
    {analyzingSample && <BriefForgeLoader expectedSeconds={5} label={`Analyzing ${project.name} with Gemini…`} />}
    <div className="tabs" aria-label="Project workspace sections">
      {(Object.keys(tabLabels) as WorkspaceTab[]).map(key=><button type="button" className={"tab " + (key===tab?"active":"")} data-tour={`tab-${key}`} aria-current={key===tab ? "true" : undefined} key={key} onClick={()=>onTab(key)}>{tabLabels[key]}</button>)}
      <button type="button" className="tab" data-tour="tab-compare" onClick={onCompare}>Scope compare</button>
    </div>
    <div className="compare-controls"><label>Viewing <select className="select" value={index} onChange={event=>onVersion(Number(event.target.value))}><VersionOptions project={project}/></select></label></div>
    {saving && <p role="status" className="form-note">Saving changes…</p>}
    {conflict && <p role="alert" className="form-note">Overlapping brief edits. Review both versions in Editable brief and remove the conflict markers before saving.</p>}
    <div className="work-grid">
      {tab==="review" && <section className="panel" data-tour="workspace-requirements" aria-labelledby="review-title">
        <div className="panel-head">
          <div><h2 id="review-title">Requirements</h2><p>Trace each decision back to the original request.</p></div>
          <div className="actions" data-tour="workspace-export">
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("pdf")}>{exportingFormat==="pdf" ? "Exporting…" : "Export PDF"}</Button>
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("docx")}>{exportingFormat==="docx" ? "Exporting…" : "Export DOCX"}</Button>
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("md")}>{exportingFormat==="md" ? "Exporting…" : "Export .md"}</Button>
          </div>
        </div>
        <div className="panel-body">
          <div className="filters" aria-label="Filter requirements">
            {(["all",...reviewStatuses] as Filter[]).map(key=><button key={key} type="button" className="filter" aria-pressed={key===filter} onClick={()=>{setFilter(key);setSelectedId("");}}>{key==="all" ? "All" : labels[key]} <span>{key==="all" ? version.items.length : counts[key]}</span></button>)}
          </div>
          {items.length ? items.map(item=>{
            const linked = quoteRange(version,item)!==null;
            const body = <><span className="req-head"><strong>{item.title}</strong><Badge status={item.status}/></span><span className="muted">{item.note || item.detail}</span>{linked && <span className="quote-caption">“{item.quote}”</span>}</>;
            return <div key={item.dbId ?? item.id}>
              {linked ? <button key={item.id} className={"requirement " + (selectedId===item.id?"selected":"")} data-quote="" type="button" onClick={()=>setSelectedId(item.id)} aria-controls="source-text" aria-pressed={selectedId===item.id}>{body}</button> : <div key={item.id} className="requirement">{body}</div>}
              <Decision item={item} {...edit}/>
            </div>;
          }) : <p className="empty">No requirements with this status.</p>}
          {deliverables.length>0 && <div className="checklist"><h3>Deliverables checklist</h3>{deliverables.map(item=><label key={item.id}><input type="checkbox" checked={version.checked?.includes(item.id) ?? false} disabled={disabled || (remote && !item.dbId)} onChange={event=>onResolve({kind:"requirements",id:remote ? item.dbId! : item.id,deliverable_checked:event.target.checked})}/>{item.title}</label>)}</div>}
        </div>
      </section>}
      {tab==="brief" && <section className="panel" data-tour="workspace-brief">
        <div className="panel-head"><div><h2>Editable brief</h2><p>Draft for v{index+1}</p></div></div>
        <div className="panel-body"><div className="field"><label htmlFor="brief-editor">Brief text</label><textarea id="brief-editor" className="editor" disabled={disabled} value={brief} onChange={event=>onDraft(event.target.value)}/></div>
          <div className="actions">
            <Button kind="primary" icon="check" disabled={disabled || conflict || !brief.trim() || brief.length>100000} onClick={()=>onSaveBrief(brief)}>Save brief</Button>
            <Button icon="copy" onClick={()=>onCopy(brief,"Brief")}>Copy brief</Button>
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("pdf", brief)}>{exportingFormat==="pdf" ? "Exporting…" : "Export PDF"}</Button>
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("docx", brief)}>{exportingFormat==="docx" ? "Exporting…" : "Export DOCX"}</Button>
            <Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("md", brief)}>{exportingFormat==="md" ? "Exporting…" : "Export .md"}</Button>
          </div>
        </div>
      </section>}
      {tab==="questions" && <section className="panel" data-tour="workspace-questions">
        <div className="panel-head"><div><h2>Client questions</h2><p>Questions to settle before work starts.</p></div><div className="actions">{onRegenerateQuestions && <Button icon="clock" disabled={disabled || regenerating} onClick={regenerate}>{regenerating ? "Regenerating…" : "Regenerate"}</Button>}{pending.length>0 && <Button icon="copy" onClick={()=>onCopy(formatClientReply(project.name,index+1,pending),"Client reply")}>Copy client reply</Button>}{pending.length>0 && <Button icon="copy" onClick={()=>onCopy(pending.map((item,i)=>`${i+1}. ${item.question}`).join("\n"),"Questions")}>Copy list</Button>}<Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("pdf")}>{exportingFormat==="pdf" ? "Exporting…" : "Export PDF"}</Button><Button icon="file" disabled={disabled || conflict} onClick={()=>void onExport("md")}>{exportingFormat==="md" ? "Exporting…" : "Export .md"}</Button></div></div>
        <div className="panel-body">{questions.length ? questions.map(item=><Answer key={item.questionDbId ?? item.id} item={item} {...edit}/>) : <p className="muted">There are no follow-up questions in this version.</p>}</div>
      </section>}
      <SourcePanel version={version} index={index} selected={selected}/>
    </div>
  </>;
}

function DiffCell({label,item,empty}: {label:string;item?: ScopeChange["before"];empty:string}) {
  return (
    <div className={"diff-side " + (item ? "present" : "absent")}>
      <span className="diff-side-label">{label}</span>
      {item ? (
        <>
          <strong>{item.title}</strong>
          <p>{item.detail}</p>
          {item.status && <small>{labels[item.status]}</small>}
        </>
      ) : (
        <small className="muted">{empty}</small>
      )}
    </div>
  );
}

export function Compare({project,projects,from,to,backendOnline=false,onRange,onProject,onOpen,onRevision}:{
  project:Project;
  projects:Project[];
  from:number;
  to:number;
  backendOnline?:boolean;
  onRange:(from:number,to:number)=>void;
  onProject:(project:Project)=>void;
  onOpen:()=>void;
  onRevision:()=>void;
}) {
  const canCompare = project.versions.length > 1;
  const fromVer = project.versions[from];
  const toVer = project.versions[to];
  const isBackendCompare = Boolean(
    canCompare && project.source === "backend" && backendOnline && fromVer?.versionId && toVer?.versionId,
  );
  const [remoteDiff,setRemoteDiff] = useState<ScopeChange[] | null>(null);
  const [loading,setLoading] = useState(false);
  const [compareError,setCompareError] = useState("");

  useEffect(() => {
    if (!isBackendCompare || !fromVer?.versionId || !toVer?.versionId) {
      setRemoteDiff(null);
      setCompareError("");
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setCompareError("");
    api
      .compareVersions(project.id, fromVer.versionId, toVer.versionId, true)
      .then(res => {
        if (!active) return;
        setRemoteDiff(mapBackendComparison(res));
      })
      .catch(err => {
        if (!active) return;
        setCompareError(err instanceof Error ? err.message : "Could not compare versions.");
        setRemoteDiff(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [isBackendCompare, project.id, fromVer?.versionId, toVer?.versionId]);

  const diff = canCompare
    ? isBackendCompare
      ? (remoteDiff ?? [])
      : diffVersions(fromVer, toVer)
    : [];
  function choose(side:"from"|"to",value:number) {
    if (side==="from") {
      const prior = Math.min(value,project.versions.length-2);
      onRange(prior,Math.max(to,prior+1));
    } else {
      const later = Math.max(1,value);
      onRange(Math.min(from,later-1),later);
    }
  }
  return <>
    <div className="page-head"><div><h1>Scope compare</h1><p>See what was added, modified, or omitted between request versions.</p></div><div className="actions"><Button icon="file" onClick={onOpen}>Open workspace</Button><Button kind="primary" icon="plus" onClick={onRevision}>Add revision</Button></div></div>
    <div className="compare-controls">
      <label>Project <select className="select" value={project.id} onChange={event=>{const selected=projects.find(item=>item.id===event.target.value);if(selected)onProject(selected);}}>{projects.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      {canCompare && <>
        <label>From <select className="select" value={from} onChange={event=>choose("from",Number(event.target.value))}><VersionOptions project={project}/></select></label>
        <label>To <select className="select" value={to} onChange={event=>choose("to",Number(event.target.value))}><VersionOptions project={project}/></select></label>
      </>}
    </div>
    {canCompare ? <>
      <div className={"metrics diff-metrics" + (isBackendCompare ? " four-cols" : "")} aria-label="Scope change totals">
        <Metric value={diff.filter(row=>row.kind==="added").length} label="Added" icon="plus" tone="teal"/>
        <Metric value={diff.filter(row=>row.kind==="changed").length} label="Modified" icon="compare" tone="amber"/>
        <Metric value={diff.filter(row=>row.kind==="removed" || row.kind==="no_longer_mentioned").length} label="Removed / Omitted" icon="close" tone="lav"/>
        {isBackendCompare && <Metric value={diff.filter(row=>row.kind==="needs_review").length} label="Needs review" icon="question" tone=""/>}
      </div>
      {compareError && <p className="panel form-error" role="alert">{compareError}</p>}
      <section className="panel" data-tour="compare-view" aria-label="Version differences">
        <div className="panel-head">
          <div>
            <h2>Changes: v{from+1} → v{to+1}</h2>
            <p>{project.name} · {diff.length} {diff.length === 1 ? "item" : "items"}</p>
          </div>
          <Badge status="version">v{from+1} vs v{to+1}</Badge>
        </div>
        <div className="panel-body">
          {loading ? (
            <BriefForgeLoader expectedSeconds={6} label="Comparing versions…" />
          ) : diff.length ? (
            <div className="diff-cards">
              {diff.map(row => (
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
                  <div className="diff-sides">
                    <DiffCell label={`v${from+1} (Earlier)`} item={row.before} empty="Absent from earlier version" />
                    <DiffCell label={`v${to+1} (Later)`} item={row.after} empty="Absent from later version" />
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="empty">No differences between these requests.</p>
          )}
        </div>
      </section>
    </> : (
      <section className="panel">
        <div className="panel-head"><div><h2>No revisions yet</h2><p>{project.name} only has one request version.</p></div></div>
        <div className="panel-body"><p className="empty">Add a second client request to compare versions. <button type="button" className="inline-link" onClick={onRevision}>Add revision</button></p></div>
      </section>
    )}
  </>;
}

function Modal({title,subtitle,drawer=false,onClose,children}:{title:string;subtitle?:string;drawer?:boolean;onClose:()=>void;children:ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const dialog = ref.current;
    dialog?.showModal();
    return ()=>{ if (dialog?.open) dialog.close(); };
  },[]);
  return <dialog ref={ref} className={"dialog " + (drawer?"drawer":"")} aria-labelledby="modal-title" onCancel={event=>{event.preventDefault();onClose();}}>
    <div className="panel-head"><div><h2 id="modal-title">{title}</h2>{subtitle && <p>{subtitle}</p>}</div><button type="button" className="close" onClick={onClose} aria-label={drawer?"Close transparency":"Close form"}>×</button></div>
    {children}
  </dialog>;
}

export function Audit({project,index,onClose}:{project:Project;index:number;onClose:()=>void}) {
  const version = project.versions[index];
  const counts = summary(version);
  const linked = version.items.flatMap(item=>{const range=quoteRange(version,item);return range ? [{item,range}] : [];});
  return <Modal title="Transparency" subtitle={`${project.name} · v${index+1}`} drawer onClose={onClose}>
    <div className="panel-body">
      <p className="muted">{version.engine==="local" ? "This draft uses a limited browser-local review." : version.engine==="remote" ? "This draft was analyzed by FastAPI + Gemini and verified deterministically." : "This sample uses hand-authored review data."} Quoted evidence is matched against the original request.</p>
      <div className="audit"><strong>Review summary</strong><p>{counts.confirmed} confirmed · {counts.unclear} unclear · {counts.missing} missing · {counts.out_of_scope} out of scope{version.unverifiedQuotes ? ` · ${version.unverifiedQuotes} unverified` : ""}</p></div>
      <div className="audit"><strong>Source links</strong><p>{linked.length} exact source {linked.length===1?"match":"matches"}. Character ranges are zero-based.</p></div>
      {linked.map(({item,range})=><div className="audit" key={item.id}><strong>{item.title}</strong><p>“{item.quote}”</p><small>Characters {range.start}–{range.end} (end exclusive){item.multipleMatches ? " · Multiple matches in source" : ""}</small></div>)}
      <div className="audit"><strong>Your edits</strong><p>{project.source === "backend" ? "Brief edits are persisted separately in the backend database without altering the original request." : "Brief edits are saved separately from the original wording in this browser."}</p></div>
    </div>
  </Modal>;
}

export function ShareModal({
  project,
  onCopyUrl,
  onClose,
}: {
  project: Project;
  onCopyUrl: (url: string) => void;
  onClose: () => void;
}) {
  const [loading, setLoading] = useState(true);
  const [updating, setUpdating] = useState(false);
  const [error, setError] = useState("");
  const [sharePath, setSharePath] = useState<string | null>(null);
  const [isActive, setIsActive] = useState(false);

  const shareUrl =
    sharePath && typeof window !== "undefined" ? `${window.location.origin}${sharePath}` : sharePath ?? "";

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    api
      .getProjectShare(project.id)
      .then(res => {
        if (!active) return;
        setIsActive(res.is_active);
        setSharePath(res.share_path);
      })
      .catch(err => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Could not load share link status.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [project.id]);

  async function enable(regenerate = false) {
    if (updating) return;
    setUpdating(true);
    setError("");
    try {
      const res = await api.enableProjectShare(project.id, regenerate);
      setIsActive(res.is_active);
      setSharePath(res.share_path);
      if (res.share_path && typeof window !== "undefined") {
        onCopyUrl(`${window.location.origin}${res.share_path}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create share link.");
    } finally {
      setUpdating(false);
    }
  }

  async function revoke() {
    if (updating) return;
    setUpdating(true);
    setError("");
    try {
      const res = await api.revokeProjectShare(project.id);
      setIsActive(res.is_active);
      setSharePath(res.share_path);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke share link.");
    } finally {
      setUpdating(false);
    }
  }

  return (
    <Modal
      title="Share read-only supervisor link"
      subtitle={`${project.name} · anyone with this link can view scope, evidence, questions, and exports`}
      onClose={onClose}
    >
      <div className="panel-body">
        {loading ? (
          <p className="muted">Checking share status…</p>
        ) : isActive && shareUrl ? (
          <>
            <div className="field">
              <label htmlFor="share-url-input">Public supervisor link</label>
              <input id="share-url-input" readOnly value={shareUrl} onFocus={e => e.currentTarget.select()} />
            </div>
            <p className="form-note">
              Supervisors can inspect requirements, source quotes, brief, and version comparisons without logging in. They cannot edit or delete anything.
            </p>
            <div className="actions">
              <Button kind="subtle" icon="close" disabled={updating} onClick={() => void revoke()}>
                Revoke link
              </Button>
              <Button kind="subtle" icon="compare" disabled={updating} onClick={() => void enable(true)}>
                Rotate link
              </Button>
              <Button kind="primary" icon="copy" disabled={updating} onClick={() => onCopyUrl(shareUrl)}>
                Copy link
              </Button>
            </div>
          </>
        ) : (
          <>
            <p className="muted">
              Generate a private, unguessable link so a supervisor or stakeholder can review this project read-only without needing an account.
            </p>
            <div className="actions">
              <Button kind="subtle" onClick={onClose}>
                Cancel
              </Button>
              <Button kind="primary" icon="copy" disabled={updating} onClick={() => void enable(false)}>
                {updating ? "Generating…" : "Create share link"}
              </Button>
            </div>
          </>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
      </div>
    </Modal>
  );
}

export function RequestForm({project,initialRequest="",initialName="",backendOnline=false,isAuthenticated=false,onClose,onSubmit}:{
  project?:Project;
  initialRequest?:string;
  initialName?:string;
  backendOnline?:boolean;
  isAuthenticated?:boolean;
  onClose:()=>void;
  onSubmit:(source:string,name:string)=>Promise<void>;
}) {
  const [name,setName] = useState(initialName);
  const [requestText,setRequestText] = useState(initialRequest);
  const [pending,setPending] = useState(false);
  const [error,setError] = useState("");
  const cancelled = useRef(false);
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const request = requestText.trim();
    const projectName = name.trim();
    if (!request || (!project && !projectName)) {
      setError(!request?"Paste or upload a client request to continue.":"Enter a project name.");
      return;
    }
    setPending(true);
    setError("");
    try {
      if (!cancelled.current) await onSubmit(request,projectName);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The request could not be reviewed. Try again.");
      setPending(false);
    }
  }
  function close() {
    if (pending) return;
    cancelled.current = true;
    onClose();
  }
  return <Modal title={project?"Add a client revision":"New project"} subtitle={project?.name} onClose={close}>
    <form onSubmit={submit}><div className="panel-body">
      {!project && <div className="field"><label htmlFor="project-name">Project name</label><input id="project-name" name="name" value={name} onChange={event=>setName(event.target.value)} placeholder="e.g. Northstar Studio" required maxLength={80}/></div>}
      <div className="field">
        <label htmlFor="request">Client request</label>
        <DocumentDropzone
          backendOnline={backendOnline}
          isAuthenticated={isAuthenticated}
          disabled={pending}
          onParsed={result => {
            setRequestText(result.extractedText);
            if (!project && !name.trim()) {
              setName(suggestProjectNameFromFilename(result.filename));
            }
          }}
          onError={setError}
        />
        <textarea id="request" name="request" value={requestText} onChange={event=>setRequestText(event.target.value)} placeholder="Paste the client’s wording here or upload a .pdf, .docx, or .md file above…" required maxLength={50000}/>
      </div>
      <p className="form-note">
        {backendOnline && isAuthenticated && (!project || project.source === "backend")
          ? "Requests and uploaded specs are analyzed by FastAPI + Gemini and saved to your encrypted workspace."
          : backendOnline && !isAuthenticated
            ? "Guest preview: reviewed locally in this browser. Use Log in, Sign up, or Demo (top right) for PDF/DOCX parsing, Gemini, & encrypted storage."
            : "Offline demo requests are reviewed locally and kept in this browser."}
      </p>
      {pending && <BriefForgeLoader expectedSeconds={5} label="Analyzing with Gemini…" />}
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="actions"><button type="button" className="btn subtle" onClick={close} disabled={pending}>Cancel</button><button type="submit" className="btn primary" disabled={pending}>{pending?"Analyzing…":project?"Save revision":"Create project"}</button></div>
    </div></form>
  </Modal>;
}

export function AuthModal({
  initialMode = "login",
  backendOnline,
  onRecheckBackend,
  onAuthenticated,
  onDemoLogin,
  onClose,
}: {
  initialMode?: "login" | "register";
  backendOnline: boolean;
  onRecheckBackend?: () => Promise<boolean>;
  onAuthenticated: (user: BackendUserOut) => Promise<void> | void;
  onDemoLogin: () => Promise<void>;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setError("");
    setPending(true);
    try {
      const online = backendOnline || (onRecheckBackend ? await onRecheckBackend() : false);
      if (!online) {
        setError("FastAPI backend is offline. Start the backend server or explore the local sample.");
        return;
      }
      const res =
        mode === "register"
          ? await api.register(email.trim(), password)
          : await api.login(email.trim(), password);
      await onAuthenticated(res.user);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setPending(false);
    }
  }

  async function handleDemo() {
    if (pending) return;
    setError("");
    setPending(true);
    try {
      await onDemoLogin();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo login failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Modal
      title={mode === "login" ? "Log in to BriefReady" : "Create your workspace"}
      subtitle="Private projects with encrypted client requests and briefs."
      onClose={() => {
        if (!pending) onClose();
      }}
    >
      <div className="panel-body">
        <div className="auth-tabs" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            className={"filter" + (mode === "login" ? " active" : "")}
            onClick={() => {
              setMode("login");
              setError("");
            }}
          >
            Log in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            className={"filter" + (mode === "register" ? " active" : "")}
            onClick={() => {
              setMode("register");
              setError("");
            }}
          >
            Sign up
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="auth-email">Work email</label>
            <input
              id="auth-email"
              type="email"
              autoComplete="email"
              placeholder="you@studio.com"
              value={email}
              onChange={event => setEmail(event.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="auth-password">Password</label>
            <input
              id="auth-password"
              type="password"
              autoComplete={mode === "register" ? "new-password" : "current-password"}
              placeholder={mode === "register" ? "At least 8 characters" : "Enter your password"}
              value={password}
              onChange={event => setPassword(event.target.value)}
              minLength={mode === "register" ? 8 : 1}
              maxLength={72}
              required
            />
          </div>
          <p className="form-note">
            Testing the app? Click <strong>Demo account</strong> to log in instantly as{" "}
            <code>judge-demo@briefready.app</code> with sample projects already loaded.
          </p>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="actions">
            <button type="button" className="btn subtle" onClick={handleDemo} disabled={pending}>
              Demo account
            </button>
            <button type="submit" className="btn primary" disabled={pending}>
              {pending
                ? mode === "register"
                  ? "Signing up…"
                  : "Logging in…"
                : mode === "register"
                  ? "Sign up"
                  : "Log in"}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  );
}


export function SettingsView({
  backendOnline,
  onRecheckBackend,
}: {
  backendOnline: boolean | null;
  onRecheckBackend: () => Promise<boolean | void>;
}) {
  const [diag, setDiag] = useState<BackendDiagnostics | null>(null);
  const [diagError, setDiagError] = useState("");
  const [loadingDiag, setLoadingDiag] = useState(false);
  const [geminiResult, setGeminiResult] = useState<BackendGeminiTestResult | null>(null);
  const [testingGemini, setTestingGemini] = useState(false);

  async function refreshDiagnostics() {
    setLoadingDiag(true);
    setDiagError("");
    try {
      await onRecheckBackend();
      const data = await api.getDiagnostics();
      setDiag(data);
    } catch (err) {
      setDiag(null);
      setDiagError(err instanceof Error ? err.message : "Could not reach FastAPI backend.");
    } finally {
      setLoadingDiag(false);
    }
  }

  async function runGeminiTest() {
    setTestingGemini(true);
    setGeminiResult(null);
    try {
      const res = await api.testGemini();
      setGeminiResult(res);
    } catch (err) {
      setGeminiResult({
        ok: false,
        model: diag?.gemini.model ?? "unknown",
        latency_ms: 0,
        error: err instanceof Error ? err.message : "Request to /api/diagnostics/gemini failed.",
      });
    } finally {
      setTestingGemini(false);
    }
  }

  useEffect(() => {
    refreshDiagnostics();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Settings & API Diagnostics</h1>
          <p>Check FastAPI, database, and Google Gemini connectivity.</p>
        </div>
        <div className="actions">
          <Button icon="clock" onClick={refreshDiagnostics}>
            {loadingDiag ? "Checking…" : "Refresh status"}
          </Button>
          <Button kind="primary" icon="audit" onClick={runGeminiTest}>
            {testingGemini ? "Testing Gemini…" : "Test Gemini API"}
          </Button>
        </div>
      </div>

      <div className="metrics" aria-label="API status overview">
        <Metric
          value={backendOnline ? 1 : 0}
          label={backendOnline ? "FastAPI online" : "FastAPI offline"}
          icon="check"
          tone={backendOnline ? "teal" : ""}
        />
        <Metric
          value={diag?.database.ok ? 1 : 0}
          label={diag?.database.ok ? `DB (${diag.database.dialect})` : "DB unavailable"}
          icon="file"
          tone={diag?.database.ok ? "teal" : "amber"}
        />
        <Metric
          value={diag?.gemini.configured ? 1 : 0}
          label={diag?.gemini.configured ? "Gemini key set" : "Gemini key missing"}
          icon="audit"
          tone={diag?.gemini.configured ? "teal" : "lav"}
        />
      </div>

      <div className="work-grid">
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Backend & Database</h2>
              <p>Target API endpoint and persistence status.</p>
            </div>
          </div>
          <div className="panel-body">
            {diagError && <p className="form-error" role="alert">{diagError}</p>}
            <div className="audit">
              <strong>API Base URL</strong>
              <p>{API_BASE_URL || "Same-origin (/api)"}</p>
              <small>Uses same-origin /api on Vercel, or http://127.0.0.1:8000 locally.</small>
            </div>
            <div className="audit">
              <strong>FastAPI /health</strong>
              <p>{backendOnline ? "Connected (status: ok)" : "Unreachable — start uvicorn app.main:app --reload"}</p>
            </div>
            <div className="audit">
              <strong>Database</strong>
              <p>
                {diag
                  ? diag.database.ok
                    ? `Connected (${diag.database.dialect})`
                    : `Error: ${diag.database.error ?? "unknown"}`
                  : "Not checked"}
              </p>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Gemini AI Provider</h2>
              <p>Live model configuration and connectivity test.</p>
            </div>
          </div>
          <div className="panel-body">
            <div className="audit">
              <strong>API Key</strong>
              <p>{diag ? (diag.gemini.configured ? "Configured (hidden on server)" : "Missing in backend/.env") : "Unknown"}</p>
            </div>
            <div className="audit">
              <strong>Primary Model</strong>
              <p>{diag?.gemini.model ?? "Unknown"}</p>
              {diag?.gemini.fallback_models?.length ? (
                <small>Fallbacks: {diag.gemini.fallback_models.join(", ")}</small>
              ) : null}
            </div>
            {geminiResult && (
              <div className="audit">
                <strong>Live Gemini Test</strong>
                <p>
                  {geminiResult.ok
                    ? `Success — ${geminiResult.model} responded "${geminiResult.reply}" in ${geminiResult.latency_ms}ms`
                    : `Failed (${geminiResult.latency_ms}ms): ${geminiResult.error}`}
                </p>
              </div>
            )}
          </div>
        </section>
      </div>
    </>
  );
}
