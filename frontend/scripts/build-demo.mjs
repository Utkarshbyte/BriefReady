import { build } from "esbuild";
import { readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const output = resolve(process.argv[2] ?? "BriefReady-Studio.html");
const result = await build({
  stdin: {
    contents: `
      import { createRoot } from "react-dom/client";
      import { BriefReady } from "./components/BriefReady";
      import "./app/base.css";
      import "./app/visual.css";
      createRoot(document.getElementById("app")).render(<BriefReady />);
    `,
    loader: "tsx",
    resolveDir: process.cwd(),
  },
  bundle: true,
  format: "iife",
  write: false,
  outdir: "demo-output",
  minify: true,
  jsx: "automatic",
  legalComments: "inline",
  define: {"process.env.NEXT_PUBLIC_API_URL": '""', "process.env.NODE_ENV": '"production"'},
  loader: {".woff": "dataurl", ".woff2": "dataurl"},
});
const css = result.outputFiles.find(file => file.path.endsWith(".css"))?.text;
const script = result.outputFiles.find(file => file.path.endsWith(".js"))?.text;
if (!css || !script) throw new Error("The standalone demo bundle is incomplete.");

const licenses = await Promise.all(["space-grotesk", "ibm-plex-mono"].map(name =>
  readFile(resolve("node_modules", "@fontsource", name, "LICENSE"), "utf8")
));
const fontNotice = licenses.join("\n\n").replaceAll("--", "- -");

await writeFile(output, `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Trace client requirements to the original request.">
<title>BriefReady | Scope review</title>
<!--\n${fontNotice}\n-->
<style>${css}</style>
</head>
<body>
<div id="app"></div>
<script>${script.replace(/<\/script/gi,"<\\/script")}</script>
</body>
</html>`);
console.log(`Standalone demo written to ${output}`);
