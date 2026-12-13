// Run from frontend with the backend virtual environment available.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { build } from "esbuild";

const bundle = await build({
  stdin: { contents: 'export * from "./lib/resolution"; export * from "./lib/api"; export * from "./lib/review";', resolveDir: process.cwd() },
  bundle: true, write: false, format: "esm", platform: "node",
});
const { api, applyResolution, clientQuestions, loadVersion, mergeBrief, projectStatus, withDraft } =
  await import("data:text/javascript;base64," + Buffer.from(bundle.outputFiles[0].contents).toString("base64"));

const ui = await build({
  stdin: { contents: `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { Workspace } from "./components/views";
    export function render(project, version, tab) {
      return renderToStaticMarkup(createElement(Workspace, {
        project: {...project, versions:[version]}, index:0, initialFilter:"all", tab, onShare: () => {}
      }));
    }
  `, resolveDir: process.cwd() },
  banner: { js: 'import { createRequire } from "node:module"; const require = createRequire(process.cwd() + "/package.json");' },
  bundle: true, write: false, format: "esm", platform: "node", jsx:"automatic",
});
const {render} = await import("data:text/javascript;base64," + Buffer.from(ui.outputFiles[0].contents).toString("base64"));

const backend = spawn(process.env.TEST_PYTHON || (process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python"), ["-u", "-c", `
import json, sys
sys.path.insert(0, "tests")
from test_resolution_workflow import TestRequirementResolutionWorkflow
case = TestRequirementResolutionWorkflow()
case.setUp()
try:
    project, version, analysis, brief = case._create_analyzed_project(case.headers_a)
    print(json.dumps([project, version]))
    headers = case.headers_a
    for line in sys.stdin:
        method, path, body = json.loads(line)
        if path == "/api/auth/demo":
            headers = {}  # Use the demo session cookie for subsequent requests.
        res = case.client.request(method, path, headers=headers, json=body)
        print(json.dumps([res.status_code, res.json()]))
finally:
    case.tearDown()
`], {
  cwd: "../backend", env: { ...process.env, DATABASE_URL: "sqlite://", GEMINI_API_KEY: "", PYTHON_DOTENV_DISABLED: "1" },
  stdio: ["pipe", "pipe", "inherit"],
});
const lines = createInterface({ input: backend.stdout })[Symbol.asyncIterator]();
async function read() {
  const line = await lines.next();
  assert.ok(!line.done, "Test backend stopped");
  return JSON.parse(line.value);
}
globalThis.fetch = async (url, init) => {
  const path = new URL(url, "http://localhost");
  backend.stdin.write(JSON.stringify([init.method || "GET", path.pathname + path.search, init.body && JSON.parse(init.body)]) + "\n");
  const [status, json] = await read();
  return Response.json(json, { status });
};

try {
  const [project, version] = await read();
  project.source = "backend";
  let v = await loadVersion(project.id, { versionId: version.id, source: version.original_text });
  await assert.rejects(api.getLatestBrief(project.id, "nonexistent-version"), {status:404});
  const original = v.items[1];
  assert.match(render(project,v,"review"), /Decision note/);
  assert.equal(render(project,v,"questions").match(/Save &amp; Confirm<\/button>/g)?.length, 3);
  const [first, second] = clientQuestions(v).filter(q => q.id === original.id);
  assert.ok(first.questionDbId && second.questionDbId !== first.questionDbId);
  const stale = v.briefVersion;
  await api.updateBrief(v.briefId, v.brief + "\nSaved footer", stale);
  const answer = { kind: "questions", id: first.questionDbId, answer: "Revenue" };
  await assert.rejects(api.resolve(answer, stale), { status: 409 });
  await assert.rejects(api.updateBrief(v.briefId, "stale", stale), { status: 409 });
  v = withDraft(project, { ...v, draft: "Draft header\n" + v.brief }, await loadVersion(project.id, v));
  assert.ok(!clientQuestions(v).find(q => q.questionDbId === answer.id).answer);
  async function change(patch) {
    const result = await api.resolve(patch, v.briefVersion);
    assert.throws(() => applyResolution(project, {...v, analysisId:"obsolete"}, patch, result));
    v = applyResolution(project, v, patch, result);
  }
  await change(answer);
  await change({...answer, answer: "Sales"});
  await change({...answer, answer: null});
  assert.ok(!v.brief.includes("Sales"));
  await change({...answer, id:second.questionDbId, answer:"CSV required", confirm_requirement:true});
  assert.equal(v.items[1].status, "confirmed");
  assert.match(render(project,v,"brief"), /Draft header/);
  assert.match(render(project,v,"questions"), /Clear answer/);
  assert.equal(v.items[1].quote, original.quote);
  assert.equal(v.items[1].evidenceVerified, original.evidenceVerified);
  assert.ok(["Saved footer", "Draft header", "CSV required"].every(value => v.draft.includes(value)));
  await change({kind:"requirements", id:original.dbId, deliverable_checked:true});
  assert.ok((await loadVersion(project.id,v)).checked.includes(original.id));
  for (const item of v.items.slice(2)) await change({kind:"requirements", id:item.dbId, status:"out_of_scope"});
  assert.equal(projectStatus(v), "ready");
  assert.match(render(project,v,"review"), /Reopen as missing/);
  assert.match(render(project,v,"review"), /Reopen as unclear/);
  await change({kind:"requirements", id:original.dbId, status:"unclear"});
  assert.equal(projectStatus(v), "review");
  assert.ok(!v.checked.includes(original.id));
  assert.match(mergeBrief("base", "mine", "theirs"), /<<<<<<< Your draft/);
  const local = {items:[{id:"a", status:"missing", question:"When?", title:"Date"}], source:""};
  const offline = applyResolution({name:"Demo"}, local, {...answer,id:"a",answer:"June",confirm_requirement:true});
  assert.equal(projectStatus(offline), "ready");
  assert.equal(clientQuestions(offline)[0].answer, "June");
  await api.demoLogin();
  await assert.rejects(api.getProject(project.id), {status:404});
  const demo = (await api.listProjects()).find(p => p.name === "Meridian Health Portal");
  assert.ok(demo);
  const {versions} = await api.getProject(demo.id);
  assert.equal(versions.length, 2);
  const [previous, latest] = await Promise.all(versions.map(async entry =>
    loadVersion(demo.id, {versionId:entry.id, source:entry.original_text})));
  assert.notEqual(previous.analysisId, latest.analysisId);
  assert.ok(latest.briefId);
  const review = render(demo, latest, "review");
  for (const target of ["requirements", "source", "export", "share", "revision"]) {
    assert.ok(review.includes('data-tour="workspace-' + target + '"'), target);
  }
  assert.match(render(demo, latest, "brief"), /data-tour="workspace-brief"/);
  const questions = render(demo, latest, "questions");
  assert.match(questions, /data-tour="workspace-questions"/);
  assert.match(questions, /Save &amp; Confirm/);
  const patch = {kind:"questions", id:clientQuestions(latest)[0].questionDbId,
    answer:"Approved in the demo", confirm_requirement:true};
  const saved = await api.resolve(patch, latest.briefVersion);
  assert.equal(saved.analysis_id, latest.analysisId);
  assert.match(saved.brief.content, /Approved in the demo/);
  assert.equal((await loadVersion(demo.id, previous)).brief, previous.brief);
  console.log("Resolution, demo isolation and walkthrough rendering checks passed");
} finally {
  backend.stdin.end();
}
