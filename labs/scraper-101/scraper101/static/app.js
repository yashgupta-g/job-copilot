// Scraper 101 lab UI. Plain JS, no build step. Talks to scraper101/webapp.py.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const main = $("#main");

// "Lesson 2: follow pages." -> "Follow pages"
const lessonTitle = (t) => {
  const x = t.replace(/^Lesson \d+:\s*/, "").replace(/\.$/, "");
  return x.charAt(0).toUpperCase() + x.slice(1);
};

// "2026-12-17T10:12:47+00:00" -> "17 Dec, 15:42" in your local time
const fmtTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

let lessons = [];
// Lesson runs live here so output survives switching pages mid-run.
const runs = {}; // id -> { lines: [{text, cls}], state: "running"|"done"|"error", net, cache, started, seconds, es }
let activeRunId = null;
const sourceCache = {};
const lessonOptions = {}; // id -> {name: value}

// ---------------------------------------------------------------- routing

function route() {
  const hash = location.hash.replace(/^#/, "") || "/";
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === hash));
  const m = hash.match(/^\/lesson\/(\d+)$/);
  if (m) return renderLesson(Number(m[1]));
  if (hash === "/playground") return renderPlayground();
  if (hash === "/data") return renderData();
  return renderOverview();
}

async function boot() {
  try {
    lessons = await api("/api/lessons");
  } catch (e) {
    main.innerHTML = `<div class="error">Could not load lessons: ${esc(e.message)}</div>`;
    return;
  }
  $("#nav-lessons").innerHTML = lessons
    .map((l) => `<a href="#/lesson/${l.id}" data-route="/lesson/${l.id}"><span class="num">${l.id}</span>${esc(l.short)}</a>`)
    .join("");
  window.addEventListener("hashchange", route);
  route();
}

// ---------------------------------------------------------------- overview

const STEPS = [
  ["Fetch", "Send an HTTP request, get HTML or JSON back. Same text as View source in Chrome.", "polite.py"],
  ["Parse", "Load the HTML as a tree, pick fields with CSS selectors like article.product_pod h3 a.", "parsers.py"],
  ["Follow links", "Go to the next page and open each item's own page. Always set a page limit.", "Lesson 2"],
  ["Store", "Save rows to CSV for eyeballing and SQLite (or Postgres) for history.", "Lesson 2"],
  ["Dedupe", "Pick a unique key (URL or id). A re-run updates rows instead of copying them.", "Lesson 2"],
  ["Schedule", "Run every few hours and find what is new, changed or gone since last time.", "Lesson 6"],
];

function renderOverview() {
  main.innerHTML = `
    <div class="page-head">
      <div class="eyebrow">Start here</div>
      <h1>How a scraper works</h1>
      <p class="sub">Six steps, the same on every site. You practise them on books.toscrape.com and quotes.toscrape.com, two sites made for scraping practice.</p>
    </div>
    <div class="card">
      <div class="steps">
        ${STEPS.map(([t, d, w], i) => `
          <div class="step"><div class="n">STEP ${i + 1}</div><h3>${t}</h3><p>${d}</p><p class="muted" style="margin-top:6px">${w}</p></div>`).join("")}
      </div>
      <p class="note" style="margin:14px 0 0"><b>Around all six: be polite.</b> Honest User-Agent, check robots.txt, wait 1 s between requests, back off on HTTP 429, cache pages while you develop. Every lesson and the playground use the same polite client.</p>
    </div>
    <div class="grid2">
      <div class="card">
        <div class="card-head"><h2>Lessons</h2></div>
        <div class="lesson-list">
          ${lessons.map((l) => `
            <a href="#/lesson/${l.id}"><span class="num">${l.id}</span>
              <div><h3>${esc(lessonTitle(l.title))}</h3><div class="muted">${esc(l.short)}</div></div></a>`).join("")}
        </div>
      </div>
      <div class="card">
        <div class="card-head"><h2>Why not LinkedIn with a dummy account?</h2></div>
        <ul style="margin:0;padding-left:18px">
          <li>LinkedIn allows one account per real person. A dummy account breaks the rules before the first request.</li>
          <li>Their terms ban bots and scrapers. Bot-like sessions get restricted, and a shared phone, IP or browser can link it to your real account.</li>
          <li>LinkedIn sued Proxycurl in 2025 over fake accounts plus scraping. Proxycurl shut down.</li>
          <li>The skills here (sessions, cookies, CSRF, hidden APIs) are the real ones. Only the target changes.</li>
        </ul>
        <p class="muted" style="margin:12px 0 0">Good real targets next: public job APIs (Greenhouse, Lever, Ashby), RSS feeds, Hacker News API, your own sites.</p>
      </div>
    </div>`;
}

// ---------------------------------------------------------------- lesson page

function renderLesson(id) {
  const l = lessons.find((x) => x.id === id);
  if (!l) {
    main.innerHTML = `<div class="error">No lesson ${id}.</div>`;
    return;
  }
  const opts = (lessonOptions[id] ||= Object.fromEntries(l.options.map((o) => [o.name, o.default])));
  const files = [l.file, "scraper101/parsers.py", "scraper101/polite.py", "scraper101/store.py"];
  main.innerHTML = `
    <div class="page-head">
      <div class="eyebrow">Lesson ${l.id} of ${lessons.length}</div>
      <h1>${esc(lessonTitle(l.title))}</h1>
      <p class="sub">Practice site: <a href="${esc(l.site)}" target="_blank" rel="noopener">${esc(l.site)}</a></p>
    </div>
    <div class="grid2">
      <div class="card"><div class="card-head"><h2>What you learn</h2></div><p class="doc">${esc(l.doc)}</p></div>
      <div class="card"><div class="card-head"><h2>Try this</h2></div>
        <ol class="try">${l.try.map((t) => `<li>${esc(t)}</li>`).join("")}</ol></div>
    </div>
    <div class="card" style="margin-top:16px">
      <div class="card-head"><h2>Run it</h2><span id="run-state"></span></div>
      <div class="controls">
        ${l.options.map((o) => o.type === "bool"
          ? `<label class="opt"><input type="checkbox" data-opt="${o.name}" ${opts[o.name] ? "checked" : ""}> ${esc(o.label)}</label>`
          : `<label class="opt"><input type="number" data-opt="${o.name}" min="${o.min}" max="${o.max}" value="${esc(opts[o.name])}"> ${esc(o.label)}</label>`).join("")}
        <span class="spacer"></span>
        <button id="stop-btn">Stop</button>
        <button id="run-btn" class="primary">Run lesson ${l.id}</button>
      </div>
      <div class="stats" id="stats"></div>
      <div class="term" id="term"></div>
    </div>
    <div class="card">
      <div class="card-head"><h2>Code</h2>
        <div class="tabs">${files.map((f, i) => `<button class="tab ${i === 0 ? "active" : ""}" data-file="${esc(f)}">${esc(f.split("/").pop())}</button>`).join("")}</div>
      </div>
      <div class="code" id="code"><div class="gutter"></div><pre class="muted">Loading...</pre></div>
    </div>`;

  main.querySelectorAll("[data-opt]").forEach((input) => {
    input.addEventListener("change", () => {
      opts[input.dataset.opt] = input.type === "checkbox" ? input.checked : input.value;
    });
  });
  $("#run-btn").addEventListener("click", () => startRun(l));
  $("#stop-btn").addEventListener("click", () => stopRun());
  main.querySelectorAll(".tab").forEach((tab) =>
    tab.addEventListener("click", () => {
      main.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
      showSource(tab.dataset.file);
    }),
  );
  showSource(l.file);
  paintRun(id);
}

// ---------------------------------------------------------------- running a lesson

function classify(text) {
  if (/Traceback|Error|error\s/.test(text) && !/^\s*\[http\] (GET|POST)/.test(text)) return "err";
  if (/^\s*\[http\] cache /.test(text)) return "cache";
  if (/robots\.txt/.test(text)) return "robots"; // a 404 here is fine: no robots.txt = allowed
  if (/^\s*\[http\] robots /.test(text)) return "robots";
  if (/^\s*\[http\] (GET|POST)\s.*-> [45]\d\d/.test(text)) return "err";
  if (/^\s*\[http\] (GET|POST)\s/.test(text)) return "net";
  if (/^\s*\[http\]/.test(text)) return "http";
  return "";
}

function startRun(l) {
  if (activeRunId !== null) {
    alert(`Lesson ${activeRunId} is still running. Stop it first.`);
    return;
  }
  const opts = lessonOptions[l.id] || {};
  const qs = new URLSearchParams({ lesson: String(l.id) });
  for (const o of l.options) {
    const v = opts[o.name];
    if (o.type === "bool" && v) qs.set(o.name, "1");
    if (o.type === "number" && v !== "" && v !== undefined) qs.set(o.name, String(v));
  }
  const run = (runs[l.id] = { lines: [], state: "running", net: 0, cache: 0, started: Date.now(), seconds: null, es: null });
  activeRunId = l.id;
  const es = new EventSource(`/api/run?${qs}`);
  run.es = es;
  es.addEventListener("start", (e) => {
    run.lines.push({ text: `$ ${JSON.parse(e.data).command}`, cls: "cmd" });
    paintRun(l.id);
  });
  es.addEventListener("line", (e) => {
    const text = JSON.parse(e.data);
    const cls = classify(text);
    if (/^\s*\[http\] (GET|POST)\s/.test(text)) run.net++; // every real request, robots.txt included
    if (cls === "cache") run.cache++;
    run.lines.push({ text, cls });
    paintRun(l.id);
  });
  es.addEventListener("done", (e) => {
    const d = JSON.parse(e.data);
    run.seconds = d.seconds;
    run.state = d.code === 0 ? "done" : "error";
    run.lines.push({ text: `exit code ${d.code} in ${d.seconds}s`, cls: d.code === 0 ? "done" : "err" });
    finishRun(l.id);
  });
  es.onerror = () => {
    // Server sends "done" before closing, so an error here means it refused
    // the run (busy) or the server went away. EventSource would retry forever.
    if (run.state === "running") {
      run.state = "error";
      run.lines.push({ text: "Stream closed. Another run may be busy, or the server stopped.", cls: "err" });
      finishRun(l.id);
    }
  };
  paintRun(l.id);
}

function stopRun() {
  if (activeRunId === null) return;
  const run = runs[activeRunId];
  run.state = "error";
  run.lines.push({ text: "Stopped by you.", cls: "err" });
  finishRun(activeRunId);
}

function finishRun(id) {
  const run = runs[id];
  if (run.es) run.es.close(); // closing the stream makes the server kill the lesson
  run.es = null;
  if (run.seconds === null) run.seconds = Math.round((Date.now() - run.started) / 100) / 10;
  if (activeRunId === id) activeRunId = null;
  paintRun(id);
}

function paintRun(id) {
  const term = $("#term");
  if (!term || !location.hash.endsWith(`/lesson/${id}`)) return; // user is on another page
  const run = runs[id];
  const runBtn = $("#run-btn");
  const stopBtn = $("#stop-btn");
  runBtn.disabled = activeRunId !== null;
  stopBtn.disabled = activeRunId !== id;
  if (!run) {
    term.innerHTML = `<div class="empty">Press Run. Output shows here line by line, like a terminal.\nGrey [http] lines are the polite client: blue = real request, green = read from cache.</div>`;
    $("#stats").innerHTML = "";
    $("#run-state").innerHTML = "";
    return;
  }
  const atBottom = term.scrollHeight - term.scrollTop - term.clientHeight < 40;
  term.innerHTML = run.lines.map((ln) => `<div class="${ln.cls}">${esc(ln.text) || " "}</div>`).join("");
  if (atBottom || run.state === "running") term.scrollTop = term.scrollHeight;
  const secs = run.seconds ?? Math.round((Date.now() - run.started) / 1000);
  $("#stats").innerHTML = `
    <div class="stat"><b>${run.net}</b><span>network requests</span></div>
    <div class="stat"><b>${run.cache}</b><span>cache hits</span></div>
    <div class="stat"><b>${secs}s</b><span>time</span></div>`;
  $("#run-state").innerHTML = {
    running: `<span class="badge warn">running...</span>`,
    done: `<span class="badge ok">finished</span>`,
    error: `<span class="badge bad">failed or stopped</span>`,
  }[run.state];
}

// ---------------------------------------------------------------- code view

const PY_KEYWORDS = "and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield";
const PY_TOKENS = new RegExp(
  [
    String.raw`(#[^\n]*)`, // 1 comment
    String.raw`([rbfRBF]{0,2}(?:"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'))`, // 2 string
    String.raw`\b(${PY_KEYWORDS})\b`, // 3 keyword
    String.raw`\b(\d+(?:\.\d+)?)\b`, // 4 number
    String.raw`(@\w+)`, // 5 decorator
  ].join("|"),
  "g",
);

function highlightPython(code) {
  let out = "";
  let last = 0;
  for (const m of code.matchAll(PY_TOKENS)) {
    out += esc(code.slice(last, m.index));
    const cls = m[1] ? "c" : m[2] ? "s" : m[3] ? "k" : m[4] ? "n" : "d";
    out += `<span class="tok-${cls}">${esc(m[0])}</span>`;
    last = m.index + m[0].length;
  }
  return out + esc(code.slice(last));
}

async function showSource(file) {
  const box = $("#code");
  if (!box) return;
  try {
    const code = (sourceCache[file] ||= (await api(`/api/source?file=${encodeURIComponent(file)}`)).code);
    if (!$("#code")) return;
    const n = code.split("\n").length;
    box.innerHTML = `<div class="gutter">${Array.from({ length: n }, (_, i) => i + 1).join("\n")}</div><pre>${highlightPython(code)}</pre>`;
  } catch (e) {
    box.innerHTML = `<pre class="error">${esc(e.message)}</pre>`;
  }
}

// ---------------------------------------------------------------- playground

const PRESETS = [
  { label: "Book titles", url: "https://books.toscrape.com/", selector: "article.product_pod h3 a", attr: "title" },
  { label: "Book prices", url: "https://books.toscrape.com/", selector: "article.product_pod p.price_color", attr: "" },
  { label: "Star rating (class)", url: "https://books.toscrape.com/", selector: "p.star-rating", attr: "class" },
  { label: "Next page link", url: "https://books.toscrape.com/", selector: "li.next a", attr: "href" },
  { label: "Quotes", url: "https://quotes.toscrape.com/", selector: "div.quote span.text", attr: "" },
  { label: "Login form token", url: "https://quotes.toscrape.com/login", selector: "input[name=csrf_token]", attr: "value" },
  { label: "JS page: div.quote (0!)", url: "https://quotes.toscrape.com/js/", selector: "div.quote", attr: "" },
  { label: "JS page: the hidden data", url: "https://quotes.toscrape.com/js/", selector: "script:not([src])", attr: "" },
];
const playState = { url: PRESETS[0].url, selector: PRESETS[0].selector, attr: PRESETS[0].attr, result: null, error: null, busy: false };

function renderPlayground() {
  main.innerHTML = `
    <div class="page-head">
      <div class="eyebrow">Tool</div>
      <h1>Selector playground</h1>
      <p class="sub">Step 2 (parse) on its own. Fetch a practice page, type a CSS selector, see what it matches. Pages are cached, so trying many selectors costs 1 request.</p>
    </div>
    <div class="card">
      <div class="chips" style="margin-bottom:14px">${PRESETS.map((p, i) => `<button class="chip" data-preset="${i}">${esc(p.label)}</button>`).join("")}</div>
      <form id="play-form" class="stack">
        <label class="field"><span>Page URL (books.toscrape.com or quotes.toscrape.com)</span>
          <input type="text" name="url" value="${esc(playState.url)}" required></label>
        <div class="row">
          <label class="field"><span>CSS selector</span><input type="text" name="selector" class="mono" value="${esc(playState.selector)}" required></label>
          <label class="field" style="max-width:180px"><span>Attribute (optional)</span><input type="text" name="attr" class="mono" placeholder="href, title, value" value="${esc(playState.attr)}"></label>
          <button class="primary" type="submit" ${playState.busy ? "disabled" : ""}>${playState.busy ? "Fetching..." : "Try it"}</button>
        </div>
      </form>
    </div>
    <div id="play-result"></div>
    <div class="card">
      <h2 style="margin-bottom:8px">Selector cheat sheet</h2>
      <table><tbody>
        <tr><td class="mono">div</td><td>every &lt;div&gt; tag</td></tr>
        <tr><td class="mono">.price_color</td><td>any tag with class price_color</td></tr>
        <tr><td class="mono">#default</td><td>the tag with id default</td></tr>
        <tr><td class="mono">article.product_pod h3 a</td><td>an &lt;a&gt; inside an &lt;h3&gt; inside &lt;article class="product_pod"&gt;</td></tr>
        <tr><td class="mono">ul &gt; li</td><td>&lt;li&gt; directly under a &lt;ul&gt; (children only)</td></tr>
        <tr><td class="mono">input[name=csrf_token]</td><td>tag with that attribute value</td></tr>
        <tr><td class="mono">a[href*=page]</td><td>links whose href contains "page"</td></tr>
        <tr><td class="mono">li:nth-of-type(2)</td><td>the 2nd &lt;li&gt; among its siblings</td></tr>
      </tbody></table>
      <p class="muted" style="margin:10px 0 0">Find one yourself: open the page in Chrome, right click the thing, Inspect, look for a stable class or id near it.</p>
    </div>`;

  main.querySelectorAll("[data-preset]").forEach((b) =>
    b.addEventListener("click", () => {
      Object.assign(playState, PRESETS[Number(b.dataset.preset)]);
      renderPlayground();
      runPlayground();
    }),
  );
  $("#play-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    playState.url = String(f.get("url"));
    playState.selector = String(f.get("selector"));
    playState.attr = String(f.get("attr"));
    runPlayground();
  });
  paintPlayResult();
}

async function runPlayground() {
  playState.busy = true;
  playState.error = null;
  if (location.hash === "#/playground") renderPlayground();
  try {
    playState.result = await api("/api/try", { url: playState.url, selector: playState.selector, attr: playState.attr });
  } catch (e) {
    playState.result = null;
    playState.error = e.message;
  }
  playState.busy = false;
  if (location.hash === "#/playground") renderPlayground();
}

function paintPlayResult() {
  const box = $("#play-result");
  if (playState.error) {
    box.innerHTML = `<div class="card"><div class="error">${esc(playState.error)}</div></div>`;
    return;
  }
  const r = playState.result;
  if (!r) return;
  box.innerHTML = `
    <div class="card">
      <div class="card-head">
        <h2>${r.count} match${r.count === 1 ? "" : "es"}${r.count > r.shown ? ` (showing ${r.shown})` : ""}</h2>
        <div class="chips">
          <span class="badge ${r.from_cache ? "ok" : "warn"}">${r.from_cache ? "from cache, 0 requests" : "fetched live, 1 request"}</span>
          <span class="badge">${(r.html_bytes / 1024).toFixed(1)} KB of HTML</span>
        </div>
      </div>
      ${r.count === 0 ? `<p class="note">Nothing matched. Check the spelling, or the data may be drawn by JavaScript (try the "JS page" presets).</p>` : ""}
      ${r.matches.map((m, i) => `
        <div class="match">
          <div class="text"><span class="muted">#${i + 1}</span> ${esc(m.text) || '<span class="muted">(no text)</span>'}</div>
          ${m.attr !== null ? `<div class="attr"><span class="muted">attribute:</span> <code>${esc(Array.isArray(m.attr) ? m.attr.join(" ") : m.attr ?? "(missing)")}</code></div>` : ""}
          <pre>${esc(m.html)}</pre>
        </div>`).join("")}
    </div>`;
}

// ---------------------------------------------------------------- saved data

async function renderData() {
  main.innerHTML = `
    <div class="page-head">
      <div class="eyebrow">Tool</div>
      <h1>Saved data</h1>
      <p class="sub">What the lessons wrote to labs/scraper-101/out and .cache. Run lesson 2 or 6 and come back.</p>
    </div>
    <div id="data-body"><div class="card muted">Loading...</div></div>`;
  let d;
  try {
    d = await api("/api/data");
  } catch (e) {
    $("#data-body").innerHTML = `<div class="error">${esc(e.message)}</div>`;
    return;
  }
  if (location.hash !== "#/data") return;
  const books = d.books.rows;
  const track = d.tracking.rows;
  const live = track.filter((r) => !r.gone_at).length;
  $("#data-body").innerHTML = `
    <div class="card">
      <div class="card-head"><h2>Page cache</h2><button class="small danger" data-reset="cache">Clear cache</button></div>
      <p style="margin:0">${d.cache.pages} pages saved (${(d.cache.bytes / 1024).toFixed(0)} KB). While a page is cached, a re-run reads it from disk and sends no request. Pages expire after 24 hours.</p>
    </div>
    <div class="card">
      <div class="card-head"><h2>books.sqlite <span class="muted">(lesson 2): ${books.length} rows</span></h2>
        <button class="small danger" data-reset="books">Delete</button></div>
      ${books.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Title</th><th>Price</th><th>Stars</th><th>Category</th><th>Stock</th><th>UPC (unique id)</th><th>First seen</th></tr></thead>
        <tbody>${books.map((b) => `<tr>
          <td><a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.title)}</a></td>
          <td class="num">£${Number(b.price).toFixed(2)}</td><td class="num">${esc(b.rating)}</td>
          <td>${esc(b.category)}</td><td class="num">${esc(b.stock_count)}</td>
          <td class="mono">${esc(b.upc)}</td><td class="muted">${esc(fmtTime(b.first_seen))}</td></tr>`).join("")}</tbody>
      </table></div>` : `<p class="muted" style="margin:0">Empty. Run <a href="#/lesson/2">lesson 2</a>.</p>`}
    </div>
    <div class="card">
      <div class="card-head"><h2>tracking.sqlite <span class="muted">(lesson 6): ${live} live, ${track.length - live} gone</span></h2>
        <button class="small danger" data-reset="tracking">Reset tracking</button></div>
      ${track.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Title</th><th>Price</th><th>First seen</th><th>Last seen</th><th>Gone at</th></tr></thead>
        <tbody>${track.map((r) => `<tr class="${r.gone_at ? "gone" : ""}">
          <td>${esc(r.title)}</td><td class="num">£${Number(r.price).toFixed(2)}</td>
          <td class="muted">${esc(fmtTime(r.first_seen))}</td><td class="muted">${esc(fmtTime(r.last_seen))}</td><td>${esc(fmtTime(r.gone_at))}</td></tr>`).join("")}</tbody>
      </table></div>` : `<p class="muted" style="margin:0">Empty. Run <a href="#/lesson/6">lesson 6</a>.</p>`}
    </div>`;
  main.querySelectorAll("[data-reset]").forEach((b) =>
    b.addEventListener("click", async () => {
      if (!confirm(`Delete ${b.dataset.reset}? This cannot be undone.`)) return;
      try {
        await api("/api/reset", { what: b.dataset.reset });
      } catch (e) {
        alert(e.message);
      }
      renderData();
    }),
  );
}

boot();
