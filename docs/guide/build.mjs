// Builds ../Job-Copilot-Architecture-Guide.pdf from guide.html.
// 1. Opens guide.html in headless Chrome (Mermaid renders the diagrams in the page).
// 2. Waits until every diagram is drawn.
// 3. Prints the page to an A4 PDF with page numbers.
// Run: cd docs/guide && npm install && npm run build      (Chrome path: env CHROME)
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.join(here, "guide.html");
const output = path.resolve(here, "..", "Job-Copilot-Architecture-Guide.pdf");
const chrome = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const port = 9400 + Math.floor(Math.random() * 400);
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "guide-chrome-"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--allow-file-access-from-files", "about:blank"], { stdio: "ignore" });

try {
  let targets;
  for (let i = 0; i < 60 && !targets; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); } catch { await sleep(250); }
  }
  if (!targets) throw new Error("Chrome did not start");
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const i = ++id;
    pending.set(i, (d) => (d.error ? reject(new Error(`${method}: ${d.error.message}`)) : resolve(d.result)));
    ws.send(JSON.stringify({ id: i, method, params }));
  });
  const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true })).result.value;

  await send("Page.enable");
  await send("Emulation.setEmulatedMedia", { media: "print" });
  await send("Page.navigate", { url: pathToFileURL(source).href });
  for (let i = 0; i < 120 && !(await evaluate("window.__done === true")); i++) await sleep(250);
  const err = await evaluate("window.__err || null");
  if (err) throw new Error(`Mermaid failed: ${err}`);
  const count = await evaluate("window.__diagrams");
  if (!count) throw new Error("No diagrams rendered (is node_modules/mermaid installed?)");

  const footer = `<div style="width:100%;font:7.5px -apple-system,Helvetica,Arial,sans-serif;color:#8a8a92;padding:0 14mm;display:flex;justify-content:space-between">
    <span>Job Copilot · Architecture and flow guide · 21 Dec 2026</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`;
  const { data } = await send("Page.printToPDF", {
    printBackground: true,
    preferCSSPageSize: true,
    displayHeaderFooter: true,
    headerTemplate: "<div></div>",
    footerTemplate: footer,
  });
  fs.writeFileSync(output, Buffer.from(data, "base64"));
  console.log(`${count} diagrams rendered -> ${output}`);
  ws.close();
} finally {
  const exited = new Promise((r) => proc.once("exit", r));
  proc.kill();
  await Promise.race([exited, sleep(5000)]);
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
