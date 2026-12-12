"use client";

import { useEffect, useRef, useState } from "react";
import { Audit, Compare, Dashboard, Icon, ProjectTile, RequestForm, SettingsView, Workspace } from "./views";
import { SpacetimeFabric } from "./SpacetimeFabric";
import type { Filter, WorkspaceTab } from "./views";
import { api, type RequirementPatch, type WorkspaceUpdate } from "../lib/api";
import { samples } from "../lib/samples";
import {
  addAndAnalyzeBackendRevision,
  analyzeSampleProjectWithGemini,
  createAndAnalyzeBackendProject,
  hydrateBackendProjects,
  mapAnalysisToVersion,
  readProjects,
  reviewProvider,
  saveProjects,
} from "../lib/review";
import type { Project, Version } from "../lib/review";

type View = "dashboard" | "workspace" | "compare" | "settings";
type Dialog = "new" | "revision" | "audit" | null;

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
  const [view, setView] = useState<View>("dashboard");
  const [projectId, setProjectId] = useState(samples[0].id);
  const [version, setVersion] = useState(0);
  const [tab, setTab] = useState<WorkspaceTab>("review");
  const [initialFilter, setInitialFilter] = useState<Filter>("all");
  const [range, setRange] = useState({ from: 0, to: 1 });
  const [dialog, setDialog] = useState<Dialog>(null);
  const [newRequest, setNewRequest] = useState("");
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
        const remoteProjects = await hydrateBackendProjects();
        if (!active) return;
        const localOnly = localProjects.filter(p => p.source !== "backend");
        setProjects([...remoteProjects, ...localOnly]);
        if (remoteProjects.length > 0) {
          setProjectId(remoteProjects[0].id);
        }
      } catch {
        // Keep local projects if hydration fails.
      }
    })();

    return () => {
      active = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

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

  function updateVersion(change: (version: Version) => Version, confirmation?: string) {
    commit(
      projects.map(item =>
        item.id !== project.id
          ? item
          : {
              ...item,
              versions: item.versions.map((snapshot, index) => (index === version ? change(snapshot) : snapshot)),
            },
      ),
      confirmation,
    );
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

  async function submit(source: string, name: string) {
    const revision = dialog === "revision";

    if (backendOnline && (!revision || project.source === "backend")) {
      const next = revision
        ? await addAndAnalyzeBackendRevision(project.id, source)
        : await createAndAnalyzeBackendProject(name, source);
      const updated = revision ? projects.map(item => (item.id === next.id ? next : item)) : [next, ...projects];
      commit(updated, revision ? "Revision analyzed with Gemini." : "Project created & analyzed with Gemini.");
      setDialog(null);
      navigate(revision && view === "compare" ? "compare" : "workspace", next);
      return;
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

  async function handleSaveBrief(value: string) {
    const snapshot = project.versions[version];
    if (project.source === "backend" && backendOnline) {
      try {
        let briefId = snapshot?.briefId;
        if (!briefId) {
          const generated = await api.generateBrief(project.id, snapshot?.versionId);
          briefId = generated.id;
        }
        const saved = await api.updateBrief(briefId, value);
        updateVersion(
          v => ({ ...v, brief: saved.content, briefId: saved.id }),
          "Brief saved to backend.",
        );
        return saved.content;
      } catch (err) {
        announce(err instanceof Error ? err.message : "Could not save brief to backend.");
        return;
      }
    }
    updateVersion(v => ({ ...v, brief: value }), "Brief saved.");
    return value;
  }

  function applyWorkspaceUpdate(update: WorkspaceUpdate) {
    setProjects(current => current.map(p => p.id !== update.analysis.project_id ? p : {
      ...p, versions: p.versions.map(v => v.versionId !== update.analysis.version_id ? v : {
        ...v, ...mapAnalysisToVersion(v.source, update.analysis, v.versionNumber, update.brief),
      }),
    }));
  }

  async function refreshWorkspace() {
    const current = project.versions[version];
    if (!current.versionId) return;
    const [analysis, brief] = await Promise.all([
      api.getLatestAnalysis(current.versionId), api.getLatestBrief(project.id, current.versionId),
    ]);
    applyWorkspaceUpdate({ analysis, brief });
  }

  async function resolveRequirement(id: string, patch: RequirementPatch) {
    if (!backendOnline) throw new Error("Connect the backend to save requirement decisions.");
    applyWorkspaceUpdate(await api.patchRequirement(id, patch));
    announce("Decision saved. Readiness and brief updated.");
  }

  async function handleRegenerateQuestions() {
    const snapshot = project.versions[version];
    if (project.source !== "backend" || !snapshot?.analysisId) return;
    try {
      await api.regenerateQuestions(snapshot.analysisId);
      await refreshWorkspace();
      announce("Clarification questions regenerated.");
    } catch (err) {
      announce(err instanceof Error ? err.message : "Could not regenerate questions.");
    }
  }

  async function copyText(value: string, label: string) {
    announce((await copy(value)) ? `${label} copied.` : "Copy is unavailable in this preview.");
  }

  async function toggle(id: string) {
    if (project.source === "backend") {
      const snapshot = project.versions[version];
      const item = snapshot.items.find(r => r.id === id);
      if (!item?.databaseId) throw new Error("This deliverable needs a database ID. Reload the project.");
      await resolveRequirement(item.databaseId, { completed: !snapshot.checked?.includes(id) });
      return;
    }
    updateVersion(snapshot => {
      const checked = new Set(snapshot.checked);
      if (checked.has(id)) checked.delete(id);
      else checked.add(id);
      return { ...snapshot, checked: [...checked] };
    });
  }

  async function recheckBackend() {
    const healthy = await api.checkHealth();
    setBackendOnline(healthy);
  }

  async function handleAnalyzeSample(target: Project) {
    if (!backendOnline) {
      announce("Start FastAPI backend to analyze with Gemini.");
      return;
    }
    try {
      const analyzed = await analyzeSampleProjectWithGemini(target);
      const updated = [analyzed, ...projects.filter(item => item.id !== analyzed.id)];
      commit(updated, `Analyzed "${analyzed.name}" with Gemini.`);
      navigate("workspace", analyzed, analyzed.versions.length - 1);
    } catch (err) {
      announce(err instanceof Error ? err.message : "Could not analyze sample with Gemini.");
    }
  }

  async function handleDeleteProject(target: Project) {
    if (!window.confirm(`Delete "${target.name}"?`)) return;
    if (target.source === "backend" && backendOnline) {
      try {
        await api.deleteProject(target.id);
      } catch (err) {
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
      <SpacetimeFabric active={theme === "spacetime"} />
      <div className="shell">
        <aside className="sidebar">
          <button className="brand" type="button" onClick={() => navigate("dashboard")} aria-label="BriefReady dashboard">
            <span className="brand-mark" aria-hidden="true">❞</span>
            <span>Brief<strong>Ready</strong></span>
          </button>
          <nav aria-label="Workspace">
            <div className="nav-label">Workspace</div>
            <button type="button" className={"nav " + (view === "dashboard" ? "active" : "")} aria-current={view === "dashboard" ? "page" : undefined} onClick={() => navigate("dashboard")}>
              <Icon name="dashboard" /><span>Dashboard</span>
            </button>
            <button type="button" className={"nav " + (view === "compare" ? "active" : "")} aria-current={view === "compare" ? "page" : undefined} onClick={compare}>
              <Icon name="compare" /><span>Scope compare</span>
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
                <strong>Dashboard</strong>
              ) : (
                <>
                  <button type="button" onClick={() => navigate("dashboard")}>Dashboard</button>
                  <span aria-hidden="true">/</span>
                  <strong>{view === "compare" ? "Scope compare" : view === "settings" ? "Settings" : project.name}</strong>
                </>
              )}
            </div>
            <div className="header-tools">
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
                onNew={request => {
                  setNewRequest(request);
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
                key={`${project.id}-${version}-${initialFilter}`}
                project={project}
                index={version}
                tab={tab}
                initialFilter={initialFilter}
                backendOnline={Boolean(backendOnline)}
                onTab={setTab}
                onVersion={value => {
                  setVersion(value);
                  setInitialFilter("all");
                }}
                onRevision={() => setDialog("revision")}
                onCompare={compare}
                onAudit={() => setDialog("audit")}
                onDelete={() => handleDeleteProject(project)}
                onAnalyzeSample={project.source !== "backend" && backendOnline ? () => handleAnalyzeSample(project) : undefined}
                onSaveBrief={handleSaveBrief}
                onRegenerateQuestions={project.source === "backend" && backendOnline ? handleRegenerateQuestions : undefined}
                onResolve={project.source === "backend" ? resolveRequirement : undefined}
                onWorkspaceChanged={refreshWorkspace}
                onToggle={toggle}
                onCopy={copyText}
              />
            )}
            {view === "compare" && (
              <Compare
                project={project}
                projects={projects}
                from={range.from}
                to={range.to}
                backendOnline={Boolean(backendOnline)}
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
      {dialog === "audit" && <Audit project={project} index={version} onClose={() => setDialog(null)} />}
      {(dialog === "new" || dialog === "revision") && (
        <RequestForm
          project={dialog === "revision" ? project : undefined}
          initialRequest={dialog === "new" ? newRequest : ""}
          backendOnline={Boolean(backendOnline)}
          onClose={() => setDialog(null)}
          onSubmit={submit}
        />
      )}
      <div className="toast" role="status" hidden={!message}>{message}</div>
    </>
  );
}
