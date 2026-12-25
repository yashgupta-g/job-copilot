import { API_URL, DASHBOARD_URL } from "./config.js";
import { extractJob } from "./extract.js";

const $ = (id) => document.getElementById(id);
const form = $("form");

function showError(msg) {
  $("error").textContent = msg;
  $("error").hidden = false;
}

async function checkApi() {
  try {
    const r = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(4000) });
    const ok = r.ok && (await r.json()).ok;
    $("api-state").textContent = ok ? "API connected" : "API unhealthy";
    $("api-state").className = ok ? "ok small" : "error small";
  } catch {
    $("api-state").textContent = "API offline";
    $("api-state").className = "error small";
    showError(`Can't reach ${API_URL}. Start Job Copilot (docker compose up) and try again.`);
  }
}

async function readPage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !/^https?:/.test(tab.url || "")) {
    showError("Open a job page (LinkedIn, Naukri or a company careers page) first.");
    return;
  }
  let data;
  try {
    const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: extractJob });
    data = res?.result;
  } catch (e) {
    showError(`Could not read this page: ${e.message}`);
    return;
  }
  if (!data) return showError("Could not read this page.");
  if (data.kind === "profile") return showPerson(data.person);
  if (data.kind === "list") return showList(data.list);

  for (const k of ["title", "company", "location", "description", "external_id", "source"]) {
    if (form.elements[k]) form.elements[k].value = data[k] || "";
  }
  form.dataset.url = data.url;
  form.dataset.postedAt = data.posted_at || "";
  $("url").textContent = data.url;
  renderPeople(data.people || []);
  $("found").textContent = data.found.length
    ? `Filled from: ${data.found.join(", ")}. Check the fields, then save.`
    : "Could not find job details here. Fill in the fields, then save.";
  form.hidden = false;
}

let pagePeople = [];

function renderPeople(people) {
  const list = $("people-list");
  list.replaceChildren();
  people.forEach((p, i) => {
    const row = document.createElement("label");
    row.className = "person";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = true;
    box.dataset.index = String(i);
    const who = document.createElement("span");
    who.className = "who";
    const name = document.createElement("strong");
    name.textContent = p.name;
    who.append(name);
    if (p.title) {
      const t = document.createElement("span");
      t.className = "muted small";
      t.textContent = p.title;
      who.append(t);
    }
    row.append(box, who);
    list.append(row);
  });
  pagePeople = people;
  $("people").hidden = people.length === 0;
}

function chosenPeople() {
  const people = pagePeople;
  return Array.from($("people-list").querySelectorAll("input[type=checkbox]"))
    .filter((b) => b.checked)
    .map((b) => people[Number(b.dataset.index)])
    .filter(Boolean);
}

// ---- LinkedIn list page (connections / people search / company People): save many at once
const listForm = $("list-form");
const PAGE_LABELS = { connections: "your connections", search: "people search", company_people: "company People tab" };
let listData = null;

function showList(list) {
  listData = list;
  const box = $("list-people");
  box.replaceChildren();
  list.people.forEach((p, i) => {
    const row = document.createElement("label");
    row.className = "person";
    const check = document.createElement("input");
    check.type = "checkbox";
    const hiddenName = /^linkedin member$/i.test(p.name); // LinkedIn hides out-of-network names
    check.checked = !hiddenName;
    check.disabled = hiddenName;
    check.dataset.index = String(i);
    const who = document.createElement("span");
    who.className = "who";
    const name = document.createElement("strong");
    name.textContent = hiddenName ? "LinkedIn Member (name hidden, can't save)" : p.name;
    if (p.degree) {
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = p.degree;
      name.append(tag);
    }
    who.append(name);
    for (const extra of [p.headline, p.current, p.location, p.connected_on && `Connected ${p.connected_on}`]) {
      if (!extra) continue;
      const t = document.createElement("span");
      t.className = "muted small";
      t.textContent = extra;
      who.append(t);
    }
    row.append(check, who);
    box.append(row);
  });
  const n = list.people.length;
  $("found").textContent = n
    ? `LinkedIn ${PAGE_LABELS[list.page] || "list"}: ${n} ${n === 1 ? "person" : "people"} found on screen. Untick anyone you don't want.`
    : "No people cards found yet. Wait for the list to load (or scroll a bit), then open this again.";
  updateListCount();
  listForm.hidden = n === 0;
}

function chosenListPeople() {
  return Array.from($("list-people").querySelectorAll("input[type=checkbox]"))
    .filter((b) => b.checked)
    .map((b) => listData.people[Number(b.dataset.index)])
    .filter(Boolean);
}

function updateListCount() {
  const n = chosenListPeople().length;
  $("list-count").textContent = `${n} selected`;
  $("save-list").textContent = `Save ${n} ${n === 1 ? "person" : "people"}`;
  $("save-list").disabled = n === 0;
}

$("list-people").addEventListener("change", updateListCount);
for (const [id, on] of [["list-all", true], ["list-none", false]]) {
  $(id).addEventListener("click", (ev) => {
    ev.preventDefault();
    $("list-people").querySelectorAll("input[type=checkbox]:not(:disabled)").forEach((b) => (b.checked = on));
    updateListCount();
  });
}

listForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("error").hidden = true;
  const btn = $("save-list");
  const people = chosenListPeople().map(({ location, ...p }) => p); // location is display only
  btn.disabled = true;
  btn.textContent = "Saving…";
  try {
    const r = await postJson("/contacts/bulk", { page: listData.page, people, find_emails: $("list-emails").checked }, 90000);
    const box = $("result");
    box.replaceChildren();
    const p = document.createElement("p");
    p.className = "ok";
    p.textContent = `Saved: ${r.new} new, ${r.updated} updated${r.skipped ? `, ${r.skipped} skipped (hidden "LinkedIn Member")` : ""}.`
      + (r.emails ? ` Guessed ${r.emails} work ${r.emails === 1 ? "email" : "emails"} (not verified).` : "");
    const a = document.createElement("a");
    a.href = `${DASHBOARD_URL}/contacts${listData.page === "connections" ? "?connection=true" : ""}`;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = "Open Contacts in Job Copilot →";
    box.append(p, a);
    box.hidden = false;
    btn.textContent = "Saved";
  } catch (e) {
    showError(`Save failed: ${e.message}`);
    updateListCount();
  }
});

// ---- LinkedIn profile page: save the person as a contact
const personForm = $("person-form");

function showPerson(p) {
  const f = personForm.elements;
  f.name.value = p?.name || "";
  f.title.value = p?.title || "";
  f.company.value = p?.company || "";
  f.email.value = p?.email || "";
  f.phone.value = p?.phone || "";
  const hint = $("contact-hint");
  if (!p?.contact_info_open) {
    hint.textContent = "For email / phone: click \"Contact info\" on the profile, then open this again. LinkedIn shows them only for 1st-degree connections who shared them.";
    hint.hidden = false;
  } else if (!p.email && !p.phone) {
    hint.textContent = "Contact info is open but shows no email or phone: this person did not share them with you. Save, then use \"Find email\" in Job Copilot for a work-email guess.";
    hint.hidden = false;
  }
  personForm.dataset.url = p?.profile_url || "";
  $("person-url").textContent = p?.profile_url || "";
  $("found").textContent = "Profile page. Check the fields, then save this person as a contact.";
  personForm.hidden = false;
}

async function postJson(path, payload, timeoutMs = 10000) {
  const r = await fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(timeoutMs),
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) {
    const detail = Array.isArray(body.detail)
      ? body.detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("\n")
      : body.detail || `${r.status} ${r.statusText}`;
    throw new Error(detail);
  }
  return body;
}

personForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("error").hidden = true;
  const f = personForm.elements;
  const btn = $("save-person");
  btn.disabled = true;
  btn.textContent = "Saving…";
  try {
    const c = await postJson("/contacts", {
      name: f.name.value.trim(),
      title: f.title.value.trim() || null,
      company: f.company.value.trim() || null,
      profile_url: personForm.dataset.url || null,
      email: f.email.value.trim() || null,
      phone: f.phone.value.trim() || null,
      relation: f.relation.value || null,
      notes: f.notes.value.trim() || null,
      source: "extension",
    });
    const box = $("result");
    box.replaceChildren();
    const p = document.createElement("p");
    p.className = "ok";
    p.textContent = `Saved ${c.name}${c.company_name ? ` (${c.company_name})` : ""} as ${c.relation.replace("_", " ")}.`;
    const a = document.createElement("a");
    a.href = `${DASHBOARD_URL}/contacts?q=${encodeURIComponent(c.name)}`;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = "Open in Job Copilot →";
    box.append(p, a);
    box.hidden = false;
    btn.textContent = "Saved";
  } catch (e) {
    showError(`Save failed: ${e.message}`);
    btn.disabled = false;
    btn.textContent = "Save contact";
  }
});

function toIso(value) {
  if (!value) return null;
  const t = Date.parse(value);
  return Number.isNaN(t) ? null : new Date(t).toISOString();
}

function renderResult(body) {
  const box = $("result");
  box.replaceChildren();
  const line = (text, cls) => {
    const p = document.createElement("p");
    p.textContent = text;
    if (cls) p.className = cls;
    box.append(p);
  };
  const job = body.job;
  const others = Array.from(new Set(job.sources.map((s) => s.source))).filter((s) => s !== form.elements.source.value);
  line(
    body.result === "new" ? "Saved as a new job." :
    body.result === "merged" ? `Saved. Same job was already found on: ${others.join(", ")}.` :
    "Already saved. Updated it.",
    "ok"
  );
  if (body.people_saved) line(`${body.people_saved} ${body.people_saved === 1 ? "person" : "people"} saved as contacts.`, "small");
  const tags = [job.role_category, job.seniority, job.location_kind].filter(Boolean).join(" · ");
  if (tags) line(tags, "muted small");
  if (job.pref) {
    line(job.pref.passed ? "Fits your preferences." : `Not a preference fit: ${job.pref.reasons.join("; ")}`, "small");
  }
  const a = document.createElement("a");
  a.href = `${DASHBOARD_URL}/jobs/${encodeURIComponent(job.id)}`;
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = "Open in Job Copilot →";
  box.append(a);
  box.hidden = false;
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("error").hidden = true;
  const f = form.elements;
  const payload = {
    source: f.source.value,
    url: form.dataset.url,
    external_id: f.external_id.value.trim() || null,
    title: f.title.value.trim(),
    company: f.company.value.trim(),
    location: f.location.value.trim() || null,
    description: f.description.value.trim() || null,
    posted_at: toIso(form.dataset.postedAt),
    people: chosenPeople(),
  };
  $("save").disabled = true;
  $("save").textContent = "Saving…";
  try {
    const body = await postJson("/capture", payload);
    renderResult(body);
    $("save").textContent = "Saved";
  } catch (e) {
    showError(`Save failed: ${e.message}`);
    $("save").disabled = false;
    $("save").textContent = "Save job";
  }
});

checkApi();
readPage();
