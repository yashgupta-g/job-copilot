/**
 * Runs inside the page you are viewing, only when you open the popup (activeTab).
 * Reads what is already on screen: no clicks, no scrolling, no extra requests.
 * Must stay self-contained: Chrome serializes this one function into the page.
 *
 * Order: JobPosting JSON-LD (structured data many job pages ship for Google),
 * then site layouts (LinkedIn, Naukri), then generic page title / text.
 * Text you select on the page wins as the description.
 * Also lists people shown with the job (hiring team) and, on a LinkedIn profile
 * page, the person you are looking at. On LinkedIn list pages (connections,
 * people search, company People tab) it lists the people cards already loaded.
 * Nothing is saved until you click Save.
 */
export function extractJob() {
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  const textOf = (el) => (el ? clean(el.innerText || el.textContent) : "");
  const first = (sels, root = document) => {
    for (const sel of sels) {
      let el = null;
      try { el = root.querySelector(sel); } catch { continue; }
      const t = textOf(el);
      if (t) return t;
    }
    return "";
  };
  const block = (sels) => {
    for (const sel of sels) {
      let el = null;
      try { el = document.querySelector(sel); } catch { continue; }
      const t = el && (el.innerText || "").trim();
      if (t && t.length > 80) return t;
    }
    return "";
  };
  const htmlToText = (html) => {
    if (!html) return "";
    const doc = new DOMParser().parseFromString(String(html), "text/html");
    doc.querySelectorAll("li").forEach((li) => li.prepend("• "));
    doc.querySelectorAll("br, p, div, li, h1, h2, h3, h4, ul, ol").forEach((el) => el.append("\n"));
    return (doc.body.textContent || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n\n").trim();
  };
  const meta = (name) =>
    document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.getAttribute("content") || "";

  const host = location.hostname;
  const source = /(^|\.)linkedin\.com$/.test(host) ? "linkedin" : /(^|\.)naukri\.com$/.test(host) ? "naukri" : "web";
  let url = location.href;
  let externalId = "";
  const found = [];

  // ---- ids and canonical urls
  if (source === "linkedin") {
    const m = url.match(/\/jobs\/view\/(?:[^/?#]*?-)?(\d{6,})/) || url.match(/[?&]currentJobId=(\d{6,})/);
    if (m) {
      externalId = m[1];
      url = `https://www.linkedin.com/jobs/view/${externalId}/`;
    }
  } else if (source === "naukri") {
    const m = location.pathname.match(/-(\d{9,})(?:\/|$)/) || url.match(/[?&]jobId=(\d{6,})/);
    if (m) externalId = m[1];
    url = location.origin + location.pathname;
  }

  // ---- 1. JobPosting JSON-LD
  let ld = null;
  const isJob = (it) => it && (it["@type"] === "JobPosting" || (Array.isArray(it["@type"]) && it["@type"].includes("JobPosting")));
  for (const sc of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const data = JSON.parse(sc.textContent);
      const items = [].concat(data, (data && data["@graph"]) || []);
      ld = items.find(isJob) || null;
    } catch { /* bad JSON on page */ }
    if (ld) break;
  }
  const job = { title: "", company: "", location: "", description: "", posted_at: "" };
  if (ld) {
    found.push("page data");
    job.title = clean(ld.title);
    const org = [].concat(ld.hiringOrganization || [])[0];
    job.company = clean(typeof org === "string" ? org : org?.name);
    const places = [].concat(ld.jobLocation || []).map((p) => {
      const a = p?.address || {};
      const country = typeof a.addressCountry === "string" ? a.addressCountry : a.addressCountry?.name;
      return [a.addressLocality, a.addressRegion, country].map(clean).filter(Boolean).join(", ");
    }).filter(Boolean);
    const remote = /TELECOMMUTE/i.test(JSON.stringify(ld.jobLocationType || ""));
    job.location = [remote ? "Remote" : "", Array.from(new Set(places)).join(" / ")].filter(Boolean).join(" - ");
    job.description = htmlToText(ld.description);
    job.posted_at = clean(ld.datePosted);
    if (!externalId) externalId = clean(ld.identifier?.value ?? (typeof ld.identifier === "string" ? ld.identifier : ""));
  }

  // ---- 2. site layouts (class names change often, so several guesses each)
  if (source === "linkedin") {
    const top = document.querySelector(
      ".job-details-jobs-unified-top-card__container--two-pane, .job-details-jobs-unified-top-card, .jobs-unified-top-card, .top-card-layout"
    ) || document;
    const title = first([
      ".job-details-jobs-unified-top-card__job-title h1", ".job-details-jobs-unified-top-card__job-title",
      ".jobs-unified-top-card__job-title", ".top-card-layout__title", "h1",
    ], top);
    const company = first([
      ".job-details-jobs-unified-top-card__company-name a", ".job-details-jobs-unified-top-card__company-name",
      ".jobs-unified-top-card__company-name", ".topcard__org-name-link", "a[href*='/company/']",
    ], top);
    let loc = first([
      ".job-details-jobs-unified-top-card__primary-description-container .tvm__text",
      ".job-details-jobs-unified-top-card__bullet", ".jobs-unified-top-card__bullet", ".topcard__flavor--bullet",
    ], top);
    const mode = Array.from(top.querySelectorAll("span, button, li"))
      .map(textOf).find((t) => /^(remote|hybrid|on-site|onsite)$/i.test(t));
    if (mode && loc && !loc.toLowerCase().includes(mode.toLowerCase())) loc = `${loc} (${mode})`;
    const desc = block(["#job-details", ".jobs-description__content", ".jobs-description-content__text", ".show-more-less-html__markup", ".jobs-box__html-content"]);
    if (title || company) found.push("LinkedIn layout");
    job.title ||= title; job.company ||= company; job.location ||= loc || mode || ""; job.description ||= desc;
  } else if (source === "naukri") {
    const title = first(["h1[class*='jd-header-title']", "[class*='jd-header-title']", "h1"]);
    const company = first(["[class*='jd-header-comp-name'] a", "[class*='jd-header-comp-name']", "a[class*='comp-name']"]);
    const locs = Array.from(document.querySelectorAll("[class*='jhc__location'] a, [class*='jhc__location'] span"))
      .map(textOf).filter(Boolean);
    const loc = Array.from(new Set(locs)).join(", ") || first(["[class*='location']"]);
    const desc = block(["[class*='JDC__dang-inner-html']", "[class*='job-desc']", "section[class*='job-desc']"]);
    if (title || company) found.push("Naukri layout");
    job.title ||= title; job.company ||= company; job.location ||= loc; job.description ||= desc;
  }

  // ---- 3. generic fallback
  if (!job.title) job.title = clean(meta("og:title")) || first(["h1"]) || clean(document.title);
  if (!job.company) job.company = clean(meta("og:site_name"));
  if (!job.description) job.description = block(["[class*='description']", "article", "main"]).slice(0, 20000);

  // ---- 4. people shown on the page (hiring team / job poster / recruiter). Guesses, you confirm.
  const people = [];
  const seenPeople = new Set();
  const NOISE = /^(•|·|\d+(st|nd|rd|th)\+?$|job poster|message|view profile|connect|follow|show all|meet the hiring team|people you can reach out to|verified|premium|\(.*\)$)/i;
  const tidyName = (s) => clean(s)
    .replace(/\(.*?\)/g, " ")
    .replace(/\s*[•·]?\s*(1st|2nd|3rd\+?)\s*(degree connection)?\s*$/i, "")
    .replace(/^view\s+|['’]s\s+(verified\s+)?profile.*$/gi, "")
    .replace(/\s+(has a )?verified.*$/i, "")
    .trim();
  const addPerson = (name, title, href) => {
    name = tidyName(name);
    if (!name || name.length > 120 || /linkedin|hiring team/i.test(name)) return;
    let profile = "";
    if (href) {
      try {
        const u = new URL(href, location.href);
        const m = u.pathname.match(/^\/in\/([^/]+)/);
        profile = m ? `https://www.linkedin.com/in/${decodeURIComponent(m[1])}/` : u.protocol.startsWith("http") ? u.href : "";
      } catch { /* bad link */ }
    }
    const key = profile || name.toLowerCase();
    if (seenPeople.has(key) || people.length >= 10) return;
    seenPeople.add(key);
    people.push({ name: name.slice(0, 200), title: clean(title).slice(0, 300) || null, profile_url: profile || null });
  };
  if (source === "linkedin" && !/^\/in\//.test(location.pathname)) {
    const roots = new Set(document.querySelectorAll(
      "[class*='hirer-card'], .jobs-poster, [class*='people-who-can-help'], .job-details-module--people"
    ));
    for (const h of document.querySelectorAll("h2, h3")) {
      if (/hiring team|job poster|people you can reach/i.test(textOf(h))) {
        roots.add(h.closest("section, .artdeco-card") || h.parentElement);
      }
    }
    for (const root of roots) {
      if (!root) continue;
      for (const a of root.querySelectorAll("a[href*='/in/']")) {
        const card = a.closest("[class*='hirer-card__container'], [class*='hirer-card'], li, .display-flex") || a.parentElement;
        const lines = (card?.innerText || a.innerText || "").split("\n").map(clean).filter(Boolean);
        const name = clean(a.querySelector("strong, span[aria-hidden='true']")?.innerText) || lines[0] || clean(a.innerText);
        const title = lines.find((ln) => tidyName(ln) !== tidyName(name) && !NOISE.test(ln) && ln.length > 3) || "";
        addPerson(name, title, a.href);
      }
    }
  } else if (source === "naukri") {
    for (const el of document.querySelectorAll("[class*='recruiter'] [class*='name'], [class*='rec-name'], [class*='posted-by'] a")) {
      const card = el.closest("[class*='recruiter'], [class*='posted-by']") || el.parentElement;
      const title = first(["[class*='designation']", "[class*='desig']"], card);
      addPerson(textOf(el), title, el.closest("a")?.href || "");
    }
  }

  // ---- 5. a LinkedIn profile page: save the person, not a job
  let person = null;
  if (source === "linkedin" && /^\/in\/[^/]+/.test(location.pathname)) {
    const name = first(["main h1", "h1"]);
    const headline = first(["main .text-body-medium.break-words", "[data-generated-suggestion-target]", "main .text-body-medium"]);
    let company = "";
    const cur = document.querySelector("button[aria-label^='Current company'], a[aria-label^='Current company']");
    const label = cur?.getAttribute("aria-label") || "";
    const m = label.match(/Current company:\s*(.+?)(\.\s|$)/i);
    if (m) company = clean(m[1]);
    if (!company) {
      const at = headline.match(/\s(?:at|@)\s+([^|•,]+)/i);
      if (at) company = clean(at[1]);
    }
    // "Contact info" box (open it on the profile first). LinkedIn shows email / phone there
    // only for your 1st-degree connections who chose to share them.
    const dialog = document.querySelector("[role='dialog'], .artdeco-modal");
    const infoOpen = !!dialog && /contact info/i.test(textOf(dialog).slice(0, 300));
    let email = "", phone = "";
    if (infoOpen) {
      const mail = dialog.querySelector("a[href^='mailto:']");
      if (mail) email = clean(decodeURIComponent(mail.getAttribute("href").slice(7).split("?")[0]));
      const tel = dialog.querySelector("a[href^='tel:']");
      if (tel) phone = clean(tel.getAttribute("href").slice(4));
      if (!phone) {
        for (const h of dialog.querySelectorAll("h3, h2, dt, header")) {
          if (!/^phone/i.test(textOf(h))) continue;
          const box = h.closest("section, dl, li") || h.parentElement;
          const num = textOf(box).replace(textOf(h), "").match(/\+?\d[\d\s\-().]{5,}\d/);
          if (num) { phone = clean(num[0]); break; }
        }
      }
    }
    const slug = location.pathname.match(/^\/in\/([^/]+)/)[1];
    person = {
      email: email.slice(0, 320) || null,
      phone: phone.slice(0, 40) || null,
      contact_info_open: infoOpen,
      name: tidyName(name).slice(0, 200),
      title: headline.slice(0, 300),
      company: company.slice(0, 200),
      profile_url: `https://www.linkedin.com/in/${decodeURIComponent(slug)}/`,
    };
  }

  // ---- 6. LinkedIn list pages: your connections, people search, a company's "People" tab.
  // Reads only the cards already loaded on screen. Never scrolls, clicks "next" or loads more:
  // you scroll / page yourself, then open the popup again (saving twice makes no duplicates).
  let listPage = null;
  const listPeople = [];
  if (source === "linkedin") {
    const path = location.pathname;
    listPage = /^\/mynetwork\/invite-connect\/connections/.test(path) ? "connections"
      : /^\/search\/results\/people/.test(path) ? "search"
      : /^\/company\/[^/]+\/people/.test(path) ? "company_people"
      : null;
  }
  if (listPage) {
    const slugOf = (href) => {
      try {
        const mt = new URL(href, location.href).pathname.match(/^\/in\/([^/]+)/);
        return mt ? decodeURIComponent(mt[1]) : null;
      } catch { return null; }
    };
    const root = document.querySelector("main") || document.body;
    const distinctSlugs = (el) => {
      const seen = new Set();
      for (const a of el.querySelectorAll("a[href*='/in/']")) {
        const x = slugOf(a.href);
        if (x) seen.add(x);
        if (seen.size > 1) break;
      }
      return seen.size;
    };
    // Visible text pieces of a card, in page order. Skips screen-reader-only text
    // ("Member's name", "View X's profile") and links to other people (mutual connections).
    const INLINE = new Set(["STRONG", "B", "EM", "I", "MARK", "SMALL", "BR", "SUP", "SUB", "U", "S", "IMG", "SVG"]);
    const hidden = (el) => {
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden") return true;
      const r = el.getBoundingClientRect();
      return cs.display !== "contents" && r.width <= 1 && r.height <= 1;
    };
    const segments = (rootEl, ownSlug) => {
      const out = [];
      const push = (t) => { t = clean(t); if (t && out[out.length - 1] !== t) out.push(t); };
      const walk = (el) => {
        if (hidden(el)) return;
        if (el.tagName === "A" && /\/in\//.test(el.getAttribute("href") || "")) {
          const other = slugOf(el.href);
          if (other && other.toLowerCase() !== ownSlug.toLowerCase()) return;
        }
        if (Array.from(el.children).every((c) => INLINE.has(c.tagName.toUpperCase()))) {
          push(el.innerText || "");
          return;
        }
        for (const n of el.childNodes) {
          if (n.nodeType === 3) push(n.textContent);
          else if (n.nodeType === 1) walk(n);
        }
      };
      walk(rootEl);
      return out;
    };
    // A card = the <li> around the profile link, else the biggest box holding only that profile.
    const cardOf = (a) => {
      const li = a.closest("li");
      if (li && root.contains(li)) return li;
      let el = a;
      while (el.parentElement && el.parentElement !== root && distinctSlugs(el.parentElement) <= 1) el = el.parentElement;
      return el;
    };
    const LIST_NOISE = /^(message|connect|follow|following|pending|invite sent|remove connection|more|more actions|send inmail|view profile|load more|show more results|show all.*|status is .*|open to work|#?hiring|premium|verified|provides services.*|.*mutual connections?|.*is a mutual connection|.*followers?|current company|search results|people|[•·…]|\.\.\.)$/i;
    const DEGREE_ONLY = /^[•·]?\s*(1st|2nd|3rd\+?)(\s+degree connection)?$/i;
    const pad = (n) => String(n).padStart(2, "0");
    const seenCards = new Set();
    const seenSlugs = new Set();
    for (const a of root.querySelectorAll("a[href*='/in/']")) {
      if (listPeople.length >= 200) break;
      const slug = slugOf(a.href);
      if (!slug) continue;
      const card = cardOf(a);
      if (seenCards.has(card)) continue; // mutual-connection links inside a card we already read
      seenCards.add(card);
      if (seenSlugs.has(slug.toLowerCase())) continue;
      seenSlugs.add(slug.toLowerCase());

      const lines = segments(card, slug);
      let name = "";
      for (const link of card.querySelectorAll("a[href*='/in/']")) {
        if (slugOf(link.href)?.toLowerCase() !== slug.toLowerCase()) continue;
        name = tidyName(segments(link, slug)[0] || "");
        if (name) break;
      }
      if (!name) name = tidyName(lines[0] || "");
      if (!name || name.length > 120) continue;

      let degree = null, connectedOn = null, current = null;
      const rest = [];
      for (const ln of lines) {
        const deg = ln.match(/(?:^|[\s•·])(1st|2nd|3rd)\+?(?:\s|$)/);
        if (deg && !degree) degree = deg[1];
        if (DEGREE_ONLY.test(ln)) continue;
        if (tidyName(ln) === name) continue;
        const conn = ln.match(/^connected on (.+)$/i);
        if (conn) {
          const t = Date.parse(conn[1]);
          if (!Number.isNaN(t)) {
            const d = new Date(t);
            connectedOn = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
          }
          continue;
        }
        if (/^current\s*:/i.test(ln)) { current = ln.slice(0, 300); continue; }
        if (/^past\s*:/i.test(ln) || LIST_NOISE.test(ln)) continue;
        rest.push(ln);
      }
      listPeople.push({
        name: name.slice(0, 200),
        headline: (rest[0] || "").slice(0, 300) || null,
        location: (rest[1] || "").slice(0, 200) || null, // shown in the popup only
        current,
        profile_url: `https://www.linkedin.com/in/${encodeURIComponent(slug)}/`,
        degree,
        connected_on: connectedOn,
      });
    }
  }

  const selected = String(window.getSelection() || "").trim();
  if (selected.length > 80) {
    job.description = selected;
    found.push("your selected text");
  }

  if (people.length) found.push(`${people.length} ${people.length === 1 ? "person" : "people"}`);

  return {
    kind: listPage ? "list" : person ? "profile" : "job",
    list: listPage ? { page: listPage, people: listPeople } : null,
    person,
    people,
    source, url, external_id: externalId || null,
    title: job.title.slice(0, 300), company: job.company.slice(0, 200), location: job.location.slice(0, 300),
    description: (job.description || "").slice(0, 60000), posted_at: job.posted_at || null,
    found,
  };
}
