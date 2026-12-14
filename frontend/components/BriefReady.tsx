"use client";

import { useEffect, useRef, useState } from "react";
import { Audit, AuthModal, Compare, Dashboard, Icon, ProjectTile, RequestForm, SettingsView, ShareModal, Workspace } from "./views";
import { DemoWalkthrough, type WalkthroughStep } from "./DemoWalkthrough";
import { LandingHome } from "./LandingHome";
import { SpacetimeFabric } from "./SpacetimeFabric";
import type { Filter, WorkspaceTab } from "./views";
import { applyResolution, withDraft } from "../lib/resolution";
import { ApiError, type Resolution, api, type BackendUserOut, type BriefExportFormat } from "../lib/api";
import { samples } from "../lib/samples";
import {
  addAndAnalyzeBackendRevision,
  analyzeSampleProjectWithGemini,
  buildStructuredExportMarkdown,
  createAndAnalyzeBackendProject,
  defaultBrief,
  downloadBlob,
  downloadMarkdown,
  hydrateBackendProjects, loadVersion,
  readProjects,
  reviewProvider,
  saveProjects,
} from "../lib/review";
import type { Project, Version } from "../lib/review";

type View = "home" | "dashboard" | "workspace" | "compare" | "settings";
type Dialog = "new" | "revision" | "audit" | "share" | null;
type AuthMode = "login" | "register" | null;

const themes = [
  { id: "spacetime", label: "Spacetime Fabric" },
  { id: "ember", label: "Ember Desk" },
  { id: "violet", label: "Violet Orbit" },
  { id: "golden", label: "Golden Hour" },
] as const;
type Theme = typeof themes[number]["id"];
const defaultTheme: Theme = "spacetime";
const themeStorageKey = "briefready.theme.v1";

function readTheme(): Theme {
  try {
    const saved = localStorage.getItem(themeStorageKey);
    return themes.find(theme => theme.id === saved)?.id ?? defaultTheme;
  } catch {
    return defaultTheme;
  }
}

async function copy(value: string) {
  try {
    await navigator.clipboard.writeText(value);
    return true;
  } catch {
    const area = document.createElement("textarea");
    const focused = document.activeElement;
    area.value = value;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      area.remove();
      if (focused instanceof HTMLElement) focused.focus();
    }
  }
}

export function BriefReady() {
  const [projects, setProjects] = useState<Project[]>(samples);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [currentUser, setCurrentUser] = useState<BackendUserOut | null>(null);
  const [authDialog, setAuthDialog] = useState<AuthMode>(null);
  const [demoPending, setDemoPending] = useState(false);
  const [tourActive, setTourActive] = useState(false);
  const [tourCompleted, setTourCompleted] = useState(false);
  const [view, setView] = useState<View>("home");
  const [projectId, setProjectId] = useState(samples[0].id);
  const [version, setVersion] = useState(0);
  const [tab, setTab] = useState<WorkspaceTab>("review");
  const [initialFilter, setInitialFilter] = useState<Filter>("all");
  const [range, setRange] = useState({ from: 0, to: 1 });
  const [dialog, setDialog] = useState<Dialog>(null);
  const [newRequest, setNewRequest] = useState("");
  const [newProjectName, setNewProjectName] = useState("");
  const [exportingFormat, setExportingFormat] = useState<BriefExportFormat | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [theme, setTheme] = useState<Theme>(defaultTheme);
  const timer = useRef<ReturnType<typeof setTimeout>>(null);
  const project = projects.find(item => item.id === projectId) ?? projects[0];
  const sample = projects.find(item => item.id === samples[0].id) ?? samples[0];

  useEffect(() => {
    const localProjects = readProjects();
    setProjects(localProjects);

    const savedTheme = readTheme();
    setTheme(savedTheme);
    document.documentElement.dataset.theme = savedTheme;

    let active = true;
    (async () => {
      const healthy = await api.checkHealth();
      if (!active) return;
      setBackendOnline(healthy);
      if (!healthy) return;
      try {
        const user = await api.getMe();
        if (!active) return;
        setCurrentUser(user);
        const remoteProjects = await hydrateBackendProjects();
        if (!active) return;
        setProjects(current => [...remoteProjects, ...current.filter(p => p.source !== "backend")]);
        if (remoteProjects.length > 0) {
          setProjectId(remoteProjects[0].id);
          setVersion(0);
        }
      } catch {
        // Not signed in yet; user can browse freely or use Log in / Sign up / Demo.
      }
    })();

    return () => {
      active = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  useEffect(() => {
    if (view !== "home" && currentUser?.email === "judge-demo@briefready.app" && !tourCompleted) {
      setTourActive(true);
    }
  }, [view, currentUser?.email, tourCompleted]);

  function changeTheme(value: string) {
    const choice = themes.find(item => item.id === value);
    if (!choice) return;
    setTheme(choice.id);
    document.documentElement.dataset.theme = choice.id;
    try {
      localStorage.setItem(themeStorageKey, choice.id);
    } catch {
      // The selected theme still applies for this session.
    }
  }

  function announce(value: string) {
    setMessage(value);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setMessage(""), 3500);
  }

  function commit(updated: Project[], confirmation?: string) {
    setProjects(updated);
    const localOnly = updated.filter(p => p.source !== "backend");
    const persisted = saveProjects(localOnly.length ? localOnly : samples);
    if (!persisted) announce("Updated for this session. Browser storage is unavailable.");
    else if (confirmation) announce(confirmation);
  }

  function updateVersion(change: (v: Version) => Version) {
    const snapshot = project.versions[version];
    setProjects(current => current.map(p => {
      if (p.id !== project.id || p.versions[version] !== snapshot) return p;
      return { ...p, versions: p.versions.map(v => v === snapshot ? change(v) : v) };
    }));
  }

  async function mutate(action: (v: Version) => Promise<Version>, notice: string) {
    if (saving || exportingFormat) return false;
    const snapshot = project.versions[version];
    setSaving(true);
    try {
      if (project.source === "backend" && (!currentUser || !backendOnline || !snapshot.analysisId)) {
        throw new Error("Reconnect and sign in to edit this version.");
      }
      const next = await action(snapshot);
      if (project.source === "backend") {
        updateVersion(() => next);
        announce(notice);
      } else {
        commit(projects.map(p => p !== project ? p : {
          ...p, versions: p.versions.map(v => v === snapshot ? next : v),
        }), notice);
      }
      return true;
    } catch (err) {
      if (handleAuthError(err)) return false;
      if (err instanceof ApiError && err.status === 409 && snapshot.versionId) {
        try {
          const latest = await loadVersion(project.id, snapshot);
          updateVersion(v => withDraft(project, v, latest));
          announce("Changes detected. Latest version loaded. Review and retry your edit.");
        } catch (refreshError) {
          if (!handleAuthError(refreshError)) announce("Conflict. Could not refresh. Copy your draft before reloading.");
        }
      } else announce(err instanceof Error ? err.message : "Could not save changes.");
      return false;
    } finally {
      setSaving(false);
    }
  }

  function resolve(change: Resolution) {
    return mutate(async v => {
      const result = project.source === "backend" ? await api.resolve(change, v.briefVersion) : undefined;
      return applyResolution(project, v, change, result);
    }, "Changes saved.");
  }

  function navigate(
    target: View,
    next = project,
    index = next.versions.length - 1,
    filter: Filter = "all",
    nextTab: WorkspaceTab = "review",
  ) {
    setView(target);
    setProjectId(next.id);
    setVersion(index);
    setTab(nextTab);
    setInitialFilter(filter);
    setRange({ from: Math.max(0, next.versions.length - 2), to: next.versions.length - 1 });
    window.scrollTo(0, 0);
  }

  function compare() {
    const selected = view === "dashboard" ? projects.find(item => item.versions.length > 1) ?? project : project;
    navigate("compare", selected);
  }

  async function handleAuthenticated(user: BackendUserOut, customNotice?: string) {
    setCurrentUser(user);
    const localOnly = readProjects().filter(p => p.source !== "backend");
    try {
      const remoteProjects = await hydrateBackendProjects();
      const merged = [...remoteProjects, ...localOnly];
      setProjects(merged);
      if (remoteProjects.length > 0) {
        setProjectId(remoteProjects[0].id);
      } else if (merged.length > 0) {
        setProjectId(merged[0].id);
      }
      setVersion(0);
      setView("dashboard");
      announce(customNotice ?? `Signed in as ${user.email}.`);
    } catch {
      setProjects(localOnly.length ? localOnly : samples);
      setView("dashboard");
    }
  }

  async function handleDemoLogin() {
    if (demoPending) return;
    setDemoPending(true);
    try {
      const online = backendOnline || (await recheckBackend());
      if (!online) {
        setView("dashboard");
        setTourCompleted(false);
        setTourActive(true);
        announce("Demo workspace active in browser (sample projects loaded).");
        return;
      }
      const res = await api.demoLogin();
      await handleAuthenticated(res.user, `Demo workspace active (${res.user.email}).`);
      setTourCompleted(false);
      setTourActive(true);
    } catch (err) {
      announce(err instanceof Error ? err.message : "Could not sign into demo account.");
    } finally {
      setDemoPending(false);
    }
  }

  async function handleLogout() {
    await api.logout();
    setCurrentUser(null);
    const localOnly = readProjects().filter(p => p.source !== "backend");
    const reset = localOnly.length ? localOnly : samples;
    setProjects(reset);
    setProjectId(reset[0].id);
    setVersion(0);
    setView("home");
    announce("Signed out.");
  }

  function handleAuthError(err: unknown): boolean {
    if (err instanceof ApiError && err.status === 401) {
      setCurrentUser(null);
      setAuthDialog("login");
      announce("Session expired. Please log in again.");
      return true;
    }
    return false;
  }

  async function submit(source: string, name: string) {
    const revision = dialog === "revision";
    const canUseBackend = Boolean(currentUser && (!revision || project.source === "backend"));
    const useBackend = canUseBackend && Boolean(backendOnline || (await recheckBackend()));

    if (revision && project.source === "backend" && !useBackend) throw new Error("Reconnect and sign in to add a revision.");
    if (useBackend) {
      try {
        const next = revision
          ? await addAndAnalyzeBackendRevision(project.id, source)
          : await createAndAnalyzeBackendProject(name, source);
        if (revision) {
          next.versions = next.versions.map(v => project.versions.find(old => old.versionId === v.versionId) ?? v);
        }
        const updated = revision ? projects.map(item => (item.id === next.id ? next : item)) : [next, ...projects];
        commit(updated, revision ? "Revision analyzed with Gemini." : "Project created & analyzed with Gemini.");
        setDialog(null);
        navigate(revision && view === "compare" ? "compare" : "workspace", next);
        return;
      } catch (err) {
        if (handleAuthError(err)) {
          setDialog(null);
          return;
        }
        throw err;
      }
    }

    const snapshot = await reviewProvider.review(source);
    const next: Project = revision
      ? { ...project, updated: "Just updated", versions: [...project.versions, snapshot] }
      : {
          id: globalThis.crypto?.randomUUID?.() ?? `project-${Date.now()}`,
          name,
          client: "Client request",
          tone: "lav",
          versions: [snapshot],
          updated: "Just updated",
          source: "local",
        };
    const updated = revision ? projects.map(item => (item.id === next.id ? next : item)) : [next, ...projects];
    commit(updated, revision ? "Revision saved." : "Project created.");
    setDialog(null);
    navigate(revision && view === "compare" ? "compare" : "workspace", next);
  }

  function handleSaveBrief(value: string) {
    return mutate(async v => {
      if (!value.trim() || value.length > 100000) throw new Error("Enter 1 to 100,000 characters.");
      if (project.source !== "backend") return { ...v, brief: value, draft: undefined };
      let id = v.briefId;
      let expected = v.briefVersion;
      if (!id) {
        const generated = await api.generateBrief(project.id, v.versionId);
        if (generated.version_id !== v.versionId || generated.project_id !== project.id) throw new Error("Version mismatch.");
        id = generated.id;
        expected = generated.version;
      }
      if (!expected) throw new Error("Refresh to load the brief version.");
      const saved = await api.updateBrief(id, value, expected);
      if (saved.id !== id || saved.version_id !== v.versionId || saved.project_id !== project.id) throw new Error("Version mismatch.");
      return { ...v, brief: saved.content, briefId: saved.id, briefVersion: saved.version, draft: undefined };
    }, "Brief saved.");
  }

  async function handleExportBrief(format: BriefExportFormat, draftBrief?: string) {
    const snapshot = project.versions[version];
    if (!snapshot || exportingFormat !== null) return;

    if (project.source === "backend" && backendOnline && currentUser) {
      if (!snapshot.analysisId) {
        announce("Analyze this request version before exporting.");
        return;
      }
      if (draftBrief !== undefined && draftBrief !== snapshot.brief && !(await handleSaveBrief(draftBrief))) return;
      setExportingFormat(format);
      try {
        const { blob, filename } = await api.exportBrief(project.id, format, snapshot.versionId);
        downloadBlob(filename, blob);
        announce(`Downloaded ${format.toUpperCase()} scope brief.`);
      } catch (err) {
        if (handleAuthError(err)) return;
        announce(err instanceof Error ? err.message : `Could not export ${format.toUpperCase()} brief.`);
      } finally {
        setExportingFormat(null);
      }
      return;
    }

    if (format === "md") {
      const briefText = draftBrief ?? snapshot.brief ?? defaultBrief(project, snapshot);
      const slug = project.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "brief";
      const content = buildStructuredExportMarkdown(project, snapshot, version + 1, briefText);
      downloadMarkdown(`${slug}-v${version + 1}-brief.md`, content);
      announce("Downloaded structured Markdown brief.");
      return;
    }

    announce("Log in or click Demo (top right) and analyze with Gemini to export PDF/DOCX, or use Export .md.");
  }

  async function handleRegenerateQuestions() {
    await mutate(async v => ({
      ...v, questions: await api.regenerateQuestions(v.analysisId!),
    }), "Clarification questions regenerated.");
  }

  async function copyText(value: string, label: string) {
    announce((await copy(value)) ? `${label} copied.` : "Copy is unavailable in this preview.");
  }

  async function recheckBackend(): Promise<boolean> {
    const healthy = await api.checkHealth();
    setBackendOnline(healthy);
    return healthy;
  }

  async function handleAnalyzeSample(target: Project) {
    const online = backendOnline || (await recheckBackend());
    if (!online) {
      announce("FastAPI backend is unreachable. Check Settings for status.");
      return;
    }
    if (!currentUser) {
      setAuthDialog("login");
      announce("Log in or click Demo (top right) to analyze with Gemini and encrypt in DB.");
      return;
    }
    try {
      const analyzed = await analyzeSampleProjectWithGemini(target);
      const updated = [analyzed, ...projects.filter(item => item.id !== analyzed.id)];
      commit(updated, `Analyzed "${analyzed.name}" with Gemini.`);
      navigate("workspace", analyzed, analyzed.versions.length - 1);
    } catch (err) {
      if (handleAuthError(err)) return;
      announce(err instanceof Error ? err.message : "Could not analyze sample with Gemini.");
    }
  }

  async function handleDeleteProject(target: Project) {
    if (!window.confirm(`Delete "${target.name}"?`)) return;
    if (target.source === "backend" && backendOnline && currentUser) {
      try {
        await api.deleteProject(target.id);
      } catch (err) {
        if (handleAuthError(err)) return;
        announce(err instanceof Error ? err.message : "Could not delete project from backend.");
        return;
      }
    }
    const remaining = projects.filter(item => item.id !== target.id);
    const nextList = remaining.length ? remaining : samples;
    commit(nextList, `Deleted "${target.name}".`);
    if (projectId === target.id) {
      setProjectId(nextList[0].id);
      setVersion(0);
      if (view !== "dashboard") setView("dashboard");
    }
  }

  function togglePin(target: Project) {
    commit(
      projects.map(item => (item.id === target.id ? { ...item, pinned: !item.pinned } : item)),
      target.pinned ? "Project unpinned." : "Project pinned.",
    );
  }

  return (
    <>
      {view === "home" && <div className="lh-backdrop" aria-hidden="true" />}
      <SpacetimeFabric active={theme === "spacetime" || view === "home"} />
      {view === "home" ? (
        <LandingHome
          currentUser={currentUser}
          demoPending={demoPending}
          onDemo={handleDemoLogin}
          onLogin={() => setAuthDialog("login")}
          onSignup={() => setAuthDialog("register")}
          onLogout={handleLogout}
          onOpenProjects={() => navigate("dashboard")}
        />
      ) : (
        <div className="shell">
          <aside className="sidebar">
            <button className="brand" type="button" onClick={() => navigate("home")} aria-label="BriefReady home">
              <span className="brand-mark" aria-hidden="true">❞</span>
              <span>Brief<strong>Ready</strong></span>
            </button>
            <nav aria-label="Workspace">
              <div className="nav-label">Workspace</div>
              <button type="button" className="nav" onClick={() => navigate("home")}>
                <Icon name="scope" /><span>Home</span>
              </button>
              <button type="button" className={"nav " + (view === "dashboard" ? "active" : "")} data-tour="nav-projects" aria-current={view === "dashboard" ? "page" : undefined} onClick={() => navigate("dashboard")}>
                <Icon name="dashboard" /><span>Dashboard</span>
              </button>
              <button type="button" className={"nav " + (view === "compare" ? "active" : "")} data-tour="nav-compare" aria-current={view === "compare" ? "page" : undefined} onClick={compare}>
                <Icon name="compare" /><span>Scope compare</span>
              </button>
              <button
                type="button"
                className="nav nav-add"
                onClick={() => {
                  setNewRequest("");
                  setNewProjectName("");
                  setDialog("new");
                }}
              >
                <Icon name="plus" /><span>Add project</span>
              </button>
            </nav>
            <nav aria-label="Recent projects">
              <div className="nav-label">Recent projects</div>
              {projects.slice(0, 5).map(item => (
                <button
                  key={item.id}
                  type="button"
                  className={"nav project-nav " + (view === "workspace" && item.id === project.id ? "active" : "")}
                  aria-current={view === "workspace" && item.id === project.id ? "page" : undefined}
                  onClick={() => navigate("workspace", item)}
                >
                  <ProjectTile project={item} />
                  <span>{item.name}</span>
                </button>
              ))}
            </nav>
            <div className="sidebar-bottom">
              <button type="button" className={"nav " + (view === "settings" ? "active" : "")} aria-current={view === "settings" ? "page" : undefined} onClick={() => navigate("settings")}>
                <Icon name="settings" /><span>Settings</span>
              </button>
            </div>
          </aside>
          <div className="main-shell">
            <header className="top">
              <div className="crumb">
                <span className="brand-mark mobile-brand" aria-hidden="true">❞</span>
                {view === "dashboard" ? (
                  <>
                    <button type="button" onClick={() => navigate("home")}>Home</button>
                    <span aria-hidden="true">/</span>
                    <strong>Dashboard</strong>
                  </>
                ) : (
                  <>
                    <button type="button" onClick={() => navigate("dashboard")}>Dashboard</button>
                    <span aria-hidden="true">/</span>
                    <strong>{view === "compare" ? "Scope compare" : view === "settings" ? "Settings" : project.name}</strong>
                  </>
                )}
              </div>
              <div className="header-tools">
                {currentUser ? (
                  <div className="account-pill">
                    <span className="account-email" title={currentUser.email}>{currentUser.email}</span>
                    <button type="button" className="btn subtle account-btn" onClick={handleLogout}>Sign out</button>
                  </div>
                ) : (
                  <div className="auth-header-actions">
                    <div className="demo-btn-wrap">
                      <button
                        type="button"
                        className="btn subtle account-btn"
                        onClick={handleDemoLogin}
                        disabled={demoPending}
                        title="Instant login as judge-demo@briefready.app"
                      >
                        {demoPending ? "Signing in…" : "Demo"}
                      </button>
                      {demoPending && (
                        <div className="demo-wakeup-box demo-wakeup-popover" role="status" aria-live="polite">
                          <span className="demo-wakeup-dot" aria-hidden="true" />
                          <span>It may take 20–30s for the database to wake up, please stay here.</span>
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      className="btn subtle account-btn"
                      onClick={() => setAuthDialog("login")}
                    >
                      Log in
                    </button>
                    <button
                      type="button"
                      className="btn primary account-btn"
                      onClick={() => setAuthDialog("register")}
                    >
                      Sign up
                    </button>
                  </div>
                )}
                <div className="theme-picker">
                  <span className="theme-swatch" aria-hidden="true" />
                  <select aria-label="Color theme" value={theme} onChange={event => changeTheme(event.target.value)}>
                    {themes.map(item => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </select>
                  <span className="theme-chevron" aria-hidden="true" />
                </div>
              </div>
            </header>
            <main className="content">
              {view === "dashboard" && (
                <Dashboard
                  projects={projects}
                  sample={sample}
                  backendOnline={Boolean(backendOnline)}
                  isAuthenticated={Boolean(currentUser)}
                  onNew={(request, suggestedName) => {
                    setNewRequest(request);
                    setNewProjectName(suggestedName ?? "");
                    setDialog("new");
                  }}
                  onSample={(target = sample, filter = "all") => navigate("workspace", target, target.versions.length - 1, filter)}
                  onOpen={item => navigate("workspace", item)}
                  onCompare={() => navigate("compare", sample)}
                  onQuestions={() => navigate("workspace", sample, sample.versions.length - 1, "all", "questions")}
                  onPin={togglePin}
                  onDelete={handleDeleteProject}
                />
              )}
              {view === "workspace" && (
                <Workspace
                  key={`${project.id}-${version}-${project.versions[version].analysisId ?? "local"}-${initialFilter}`}
                  project={project}
                  index={version}
                  tab={tab}
                  initialFilter={initialFilter}
                  exportingFormat={exportingFormat}
                  onTab={setTab}
                  onVersion={value => {
                    setVersion(value);
                    setInitialFilter("all");
                  }}
                  onRevision={() => setDialog("revision")}
                  onCompare={compare}
                  onAudit={() => setDialog("audit")}
                  onShare={project.source === "backend" && currentUser ? () => setDialog("share") : undefined}
                  onDelete={() => handleDeleteProject(project)}
                  onAnalyzeSample={project.source !== "backend" && backendOnline ? () => handleAnalyzeSample(project) : undefined}
                  onSaveBrief={handleSaveBrief}
                  onExport={handleExportBrief}
                  onRegenerateQuestions={project.source === "backend" && backendOnline && currentUser ? handleRegenerateQuestions : undefined}
                  onResolve={resolve}
                  saving={saving}
                  onDraft={draft => updateVersion(v => ({ ...v, draft }))}
                  onCopy={copyText}
                />
              )}
              {view === "compare" && (
                <Compare
                  project={project}
                  projects={projects}
                  from={range.from}
                  to={range.to}
                  backendOnline={Boolean(backendOnline && currentUser)}
                  onRange={(from, to) => setRange({ from, to })}
                  onProject={item => navigate("compare", item)}
                  onOpen={() => navigate("workspace", project)}
                  onRevision={() => setDialog("revision")}
                />
              )}
              {view === "settings" && (
                <SettingsView
                  backendOnline={backendOnline}
                  onRecheckBackend={recheckBackend}
                />
              )}
            </main>
          </div>
        </div>
      )}
      {dialog === "audit" && <Audit project={project} index={version} onClose={() => setDialog(null)} />}
      {dialog === "share" && project.source === "backend" && (
        <ShareModal
          project={project}
          onCopyUrl={url => void copyText(url, "Share link")}
          onClose={() => setDialog(null)}
        />
      )}
      {(dialog === "new" || dialog === "revision") && (
        <RequestForm
          project={dialog === "revision" ? project : undefined}
          initialRequest={dialog === "new" ? newRequest : ""}
          initialName={dialog === "new" ? newProjectName : ""}
          backendOnline={Boolean(backendOnline)}
          isAuthenticated={Boolean(currentUser)}
          onClose={() => setDialog(null)}
          onSubmit={submit}
        />
      )}
      {authDialog && (
        <AuthModal
          key={authDialog}
          initialMode={authDialog}
          backendOnline={Boolean(backendOnline)}
          onRecheckBackend={recheckBackend}
          onAuthenticated={handleAuthenticated}
          onDemoLogin={handleDemoLogin}
          onClose={() => setAuthDialog(null)}
        />
      )}
      <DemoWalkthrough
        active={tourActive}
        steps={[
          {
            id: "intro",
            title: "Walking you through the dashboard",
            description: "First we'll show you around the dashboard, where to paste or upload client briefs and manage your projects. Then we'll open a live sample run.",
            onEnter: () => setView("dashboard"),
          },
          {
            id: "intake",
            selector: '[data-tour="intake-card"]',
            highlightSelector: '[data-tour="nav-projects"]',
            title: "Paste or upload a client brief",
            description: "Drop a messy email, meeting notes, or a .pdf / .docx / .md spec here. Gemini extracts requirements, ambiguities, and missing decisions.",
            onEnter: () => setView("dashboard"),
          },
          {
            id: "projects",
            selector: '[data-tour="projects-section"]',
            highlightSelector: '[data-tour="nav-projects"]',
            title: "Your analyzed projects",
            description: "Each card shows whether a brief is ready or needs review, with quick search, pin, and filter controls.",
            onEnter: () => setView("dashboard"),
          },
          {
            id: "sample-intro",
            title: "Now let's look at a sample run",
            description: "We'll open a sample project and walk through every tab: Review, Original Request, Export, Editable Brief, Client Questions, Share, Revisions, and Scope Compare.",
            onEnter: () => setView("dashboard"),
          },
          {
            id: "requirements",
            selector: '[data-tour="workspace-requirements"]',
            highlightSelector: '[data-tour="tab-review"]',
            title: "Review tab: Requirements",
            description: "Filter by status, check source quotes, or open Resolve to confirm a requirement with a decision note or mark it Out of scope.",
            onEnter: () => {
              const target = projects.find(p => p.versions.length > 1) ?? projects[0];
              if (target) {
                setProjectId(target.id);
                setVersion(Math.max(0, target.versions.length - 1));
              }
              setTab("review");
              setView("workspace");
            },
          },
          {
            id: "source",
            selector: '[data-tour="workspace-source"]',
            highlightSelector: '[data-tour="tab-review"]',
            title: "Original request (Evidence panel)",
            description: "The client's exact wording stays untouched on the right. Selecting a requirement highlights its verified quote inside the original text.",
            onEnter: () => {
              setTab("review");
              setView("workspace");
            },
          },
          {
            id: "export",
            selector: '[data-tour="workspace-export"]',
            highlightSelector: '[data-tour="tab-review"]',
            title: "Export PDF, DOCX, or Markdown",
            description: "One-click export packages the structured brief, verified quotes, and open questions into a clean PDF, Word doc, or .md file.",
            onEnter: () => {
              setTab("review");
              setView("workspace");
            },
          },
          {
            id: "brief",
            selector: '[data-tour="workspace-brief"]',
            highlightSelector: '[data-tour="tab-brief"]',
            title: "Editable brief tab",
            description: "Review and refine the generated scope brief here. Saving edits updates the brief without ever altering the client's original request.",
            onEnter: () => {
              setTab("brief");
              setView("workspace");
            },
          },
          {
            id: "questions",
            selector: '[data-tour="workspace-questions"]',
            highlightSelector: '[data-tour="tab-questions"]',
            title: "Client questions tab",
            description: "Copy pending questions for the client and record each answer here. Save & Confirm also confirms the linked requirement in one step.",
            onEnter: () => {
              setTab("questions");
              setView("workspace");
            },
          },
          {
            id: "revision",
            selector: '[data-tour="workspace-revision"]',
            highlightSelector: '[data-tour="tab-review"]',
            title: "Add revision (v2, v3…)",
            description: "When the client sends an updated email or new PDF, click Add revision to analyze the new version without losing earlier history.",
            onEnter: () => {
              setTab("review");
              setView("workspace");
            },
          },
          {
            id: "share",
            selector: '[data-tour="workspace-share"], [data-tour="workspace-actions"]',
            highlightSelector: '[data-tour="tab-review"]',
            title: "Share with a supervisor",
            description: "Generate a private, read-only /share link so a supervisor or stakeholder can inspect requirements, quotes, brief, and exports without logging in.",
            onEnter: () => {
              setTab("review");
              setView("workspace");
            },
          },
          {
            id: "compare",
            selector: '[data-tour="compare-view"]',
            highlightSelector: '[data-tour="nav-compare"]',
            title: "Scope compare (v1 vs v2)",
            description: "See exactly what was Added, Modified, or Omitted between client versions, combining deterministic similarity checks with Gemini.",
            onEnter: () => {
              const multi = projects.find(p => p.versions.length > 1) ?? projects[0];
              if (multi) {
                setProjectId(multi.id);
                setRange({ from: Math.max(0, multi.versions.length - 2), to: Math.max(1, multi.versions.length - 1) });
              }
              setView("compare");
            },
          },
        ] satisfies WalkthroughStep[]}
        onComplete={() => {
          setTourCompleted(true);
          setTourActive(false);
          setTab("review");
          setView("dashboard");
        }}
      />
      <div className="toast" role="status" hidden={!message}>{message}</div>
    </>
  );
}
