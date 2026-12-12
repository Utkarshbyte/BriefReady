import assert from "node:assert/strict";
import { after, afterEach, beforeEach, test } from "node:test";
import { mkdtemp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { build } from "esbuild";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><html><body></body></html>", { url: "http://localhost" });
for (const key of ["window", "document", "localStorage", "HTMLElement", "HTMLTextAreaElement", "HTMLSelectElement", "Event", "MouseEvent"])
  Object.defineProperty(globalThis, key, { value: dom.window[key], configurable: true });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const { act, createElement } = await import("react");
const { createRoot } = await import("react-dom/client");
const mockApi = {};
globalThis.__clientReplyApi = mockApi;
const temp = await mkdtemp(new URL("./.reply-test-", import.meta.url).pathname);
await build({
  entryPoints: [new URL("../components/ClientReply.tsx", import.meta.url).pathname],
  outfile: `${temp}/component.cjs`, bundle: true, platform: "node", format: "cjs", jsx: "automatic",
  external: ["react", "react-dom"],
  plugins: [{ name: "mock-api", setup(builder) {
    builder.onResolve({ filter: /lib\/api$/ }, () => ({ path: "mock-api", namespace: "mock" }));
    builder.onLoad({ filter: /.*/, namespace: "mock" }, () => ({ contents: "export const api = globalThis.__clientReplyApi;" }));
  } }],
});
const { ClientReply } = createRequire(import.meta.url)(`${temp}/component.cjs`);
await build({
  stdin: {
    contents: 'export {Workspace} from "./components/views"; export {RequirementDecision} from "./components/RequirementDecision"; export {mapAnalysisToVersion, projectStatus, clientQuestions} from "./lib/review";',
    resolveDir: new URL("..", import.meta.url).pathname, loader: "tsx",
  },
  outfile: `${temp}/workflow.cjs`, bundle: true, platform: "node", format: "cjs", jsx: "automatic", external: ["react", "react-dom"],
  plugins: [{ name: "mock-api", setup(builder) {
    builder.onResolve({ filter: /lib\/api$/ }, () => ({ path: "mock-api", namespace: "mock" }));
    builder.onLoad({ filter: /.*/, namespace: "mock" }, () => ({ contents: 'export const api = globalThis.__clientReplyApi; export const API_BASE_URL = "http://localhost";' }));
  } }],
});
const { Workspace, mapAnalysisToVersion, projectStatus, clientQuestions } = createRequire(import.meta.url)(`${temp}/workflow.cjs`);
let root, container;
const defaultProps = { storageKey: "reply:analysis-1:Q-001", analysisId: "analysis-1", questionId: "Q-001", online: true };
const savedReply = content => ({ content, status: "answered", explanation: "The date is specified.", source_quote: content, follow_up: null, model_name: "mock", checked_at: "2026-12-12", updated_at: "2026-12-12" });
async function render(props = {}) {
  await act(async () => { root.render(createElement(ClientReply, { ...defaultProps, ...props })); });
}
async function type(value) {
  await act(async () => {
    const field = container.querySelector("textarea");
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(field, value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function click(text) {
  const button = [...container.querySelectorAll("button")].find(node => node.textContent.includes(text));
  assert.ok(button, text);
  await act(async () => { button.click(); });
}
beforeEach(() => {
  localStorage.clear();
  container = document.createElement("div"); document.body.append(container); root = createRoot(container);
  mockApi.getReply = async () => null;
  mockApi.saveReply = async (_, __, content) => ({ ...savedReply(content), status: "unchecked" });
  mockApi.checkReply = async (_, __, content) => savedReply(content);
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); });
after(async () => { await rm(temp, { recursive: true, force: true }); dom.window.close(); delete globalThis.__clientReplyApi; });

test("renders answered result and hides it as soon as reply text changes", async () => {
  await render(); await type("15 January 2027"); await click("Check with Gemini");
  assert.match(container.textContent, /Answered/);
  assert.equal(container.querySelector("blockquote").textContent, "“15 January 2027”");
  await type("Not decided");
  assert.equal(container.querySelector(".reply-assessment"), null);
  assert.match(container.textContent, /Previous assessments do not apply/);
});

test("failed checks retain the draft for retry and navigation", async () => {
  mockApi.checkReply = async () => { throw new Error("Gemini unavailable. Your reply is saved; try again."); };
  await render(); await type("15 January 2027"); await click("Check with Gemini");
  assert.match(container.querySelector('[role="alert"]').textContent, /Gemini unavailable/);
  assert.equal(container.querySelector("textarea").value, "15 January 2027");
  assert.equal(localStorage.getItem(defaultProps.storageKey), "15 January 2027");
  mockApi.checkReply = async (_, __, content) => savedReply(content);
  await click("Check with Gemini");
  assert.ok(container.querySelector(".reply-answered"));
});

test("offline mode saves a draft but never invents an AI verdict", async () => {
  let called = false; mockApi.checkReply = async () => { called = true; };
  await render({ online: false }); await type("Client says next month");
  assert.equal(localStorage.getItem(defaultProps.storageKey), "Client says next month");
  assert.ok([...container.querySelectorAll("button")].every(button => button.disabled));
  assert.equal(called, false);
  assert.equal(container.querySelector(".reply-assessment"), null);
});

test("local unsent edits take precedence over a saved server assessment", async () => {
  localStorage.setItem(defaultProps.storageKey, "New reply");
  mockApi.getReply = async () => savedReply("Old reply");
  await render();
  assert.equal(container.querySelector("textarea").value, "New reply");
  assert.equal(container.querySelector(".reply-assessment"), null);
});

test("loads saved assessment from the server on a fresh visit", async () => {
  mockApi.getReply = async () => savedReply("15 January 2027");
  await render();
  assert.equal(container.querySelector("textarea").value, "15 January 2027");
  assert.ok(container.querySelector(".reply-answered"));
});

test("empty input cannot be sent and active checks prevent duplicate requests", async () => {
  await render();
  assert.ok([...container.querySelectorAll("button")].every(button => button.disabled));
  await type("A client reply");
  let finish;
  mockApi.checkReply = () => new Promise(resolve => { finish = resolve; });
  await click("Check with Gemini");
  assert.equal(container.querySelector("textarea").disabled, true);
  assert.ok([...container.querySelectorAll("button")].every(button => button.disabled));
  await act(async () => { finish(savedReply("A client reply")); });
  assert.equal(container.querySelector("textarea").disabled, false);
});

test("separate question keys do not share reply drafts", async () => {
  localStorage.setItem("another-question", "Unrelated reply");
  await render({ online: false });
  assert.equal(container.querySelector("textarea").value, "");
});

function analysisFixture(status = "missing", completed = false) {
  return { analysis_id: "analysis-1", project_id: "project-1", version_id: "version-1", status: "completed",
    summary: { confirmed: status === "confirmed" ? 1 : 0, unclear: 0, missing: status === "missing" ? 1 : 0, unverified_quotes: 0 },
    requirements: [{ id: "REQ-001", database_id: "req-db-1", title: "Website pages", category: "feature", status,
      evidence_verified: false, evidence_spans: [], source_quote: null, reason: "Page count missing.", completed,
      decision_note: status === "confirmed" ? "Home, About and Contact agreed." : null, history: [] }],
    questions: [{ id: "Q-001", database_id: "question-db-1", requirement_id: "REQ-001", question: "Which pages?", priority: "high" }],
  };
}

function fixtureProject(analysis, brief = "Original editable brief") {
  return { id: "project-1", name: "Test workspace", client: "Client request", tone: "lav", updated: "Today", source: "backend",
    versions: [mapAnalysisToVersion("Build a website.", analysis, 1, { id: "brief-1", project_id: "project-1", version_id: "version-1", content: brief })] };
}
async function renderWorkspace(project, tab = "review", extra = {}) {
  await act(async () => { root.render(createElement(Workspace, {
    project, index: 0, tab, initialFilter: "all", backendOnline: true,
    onTab() {}, onVersion() {}, onRevision() {}, onCompare() {}, onAudit() {}, onDelete() {}, onCopy() {},
    onSaveBrief: async value => value, onToggle: async () => {}, onResolve: async () => {}, ...extra,
  })); });
}

test("requirement resolution needs a note and refreshes readiness and brief", async () => {
  let called = false;
  const before = fixtureProject(analysisFixture());
  await renderWorkspace(before, "review", { onResolve: async (id, patch) => {
    called = true;
    assert.equal(id, "req-db-1");
    assert.equal(patch.status, "confirmed");
    assert.equal(patch.decision_note, "Three pages agreed.");
    await renderWorkspace(fixtureProject(analysisFixture("confirmed"), "Synchronized confirmed brief"));
  } });
  const save = [...container.querySelectorAll("button")].find(b => b.textContent === "Save decision");
  assert.equal(save.disabled, true);
  await type("Three pages agreed."); await click("Save decision");
  assert.equal(called, true);
  assert.equal(container.querySelector(".title-line .badge").textContent, "Ready");
  assert.match(container.textContent, /Home, About and Contact agreed/);
});

test("database checklist state hydrates and failed changes keep the existing value", async () => {
  const project = fixtureProject(analysisFixture("confirmed", true));
  await renderWorkspace(project, "review", { onToggle: async () => { throw new Error("Database unavailable"); } });
  const checkbox = container.querySelector('.checklist input[type="checkbox"]');
  assert.equal(checkbox.checked, true);
  await act(async () => checkbox.click());
  assert.equal(checkbox.checked, true);
  assert.match(container.querySelector('[role="alert"]').textContent, /Database unavailable/);
});

test("out of scope counts as resolved and is excluded from deliverables", async () => {
  const project = fixtureProject(analysisFixture("out_of_scope"));
  assert.equal(projectStatus(project.versions[0]), "ready");
  await renderWorkspace(project);
  assert.equal(container.querySelector(".checklist"), null);
  assert.equal(container.querySelector(".title-line .badge").textContent, "Ready");
});

test("every generated question is retained even when two questions reference one requirement", async () => {
  const analysis = analysisFixture();
  analysis.questions.push({ ...analysis.questions[0], id: "Q-002", database_id: "question-db-2", question: "Who provides content?" });
  const project = fixtureProject(analysis);
  assert.equal(clientQuestions(project.versions[0]).length, 2);
  await renderWorkspace(project, "questions");
  assert.equal(container.querySelectorAll(".client-reply textarea").length, 2);
});

test("server scope updates refresh a clean brief without overwriting unsaved user edits", async () => {
  await renderWorkspace(fixtureProject(analysisFixture()), "brief");
  await renderWorkspace(fixtureProject(analysisFixture("confirmed"), "Fresh server scope"), "brief");
  assert.equal(container.querySelector("#brief-editor").value, "Fresh server scope");
  await type("Unsaved user notes");
  await renderWorkspace(fixtureProject(analysisFixture("confirmed", true), "Newer checklist snapshot"), "brief");
  assert.equal(container.querySelector("#brief-editor").value, "Unsaved user notes");
});

test("save client answer uses the requested question PATCH API and refreshes the workspace", async () => {
  let refreshed = false;
  mockApi.saveQuestionReply = async (id, content) => {
    assert.equal(id, "question-db-1");
    return { reply: { ...savedReply(content), status: "unchecked" } };
  };
  await render({ questionDatabaseId: "question-db-1", onSaved: async () => { refreshed = true; } });
  await type("Home, About and Contact."); await click("Save reply");
  assert.equal(refreshed, true);
});
