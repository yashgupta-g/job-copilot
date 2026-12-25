# Job Copilot Saver (Chrome extension)

Saves the job you are looking at to your local Job Copilot, with one click.
Works on LinkedIn, Naukri and any job page (company careers pages, Instahyre, Wellfound, ...).

## Rules it follows
- Runs **only when you click** the toolbar button (or press Alt+Shift+S). No background crawling, no auto-scrolling, no clicks.
- It reads the page you already have open. It never logs in, never stores passwords, never applies.
- It sends data only to your own API at `http://localhost:8010`.

## Install (once)
1. Start Job Copilot: `docker compose -f infra/docker-compose.yml up -d --build --wait`.
2. Open `chrome://extensions`, turn on **Developer mode** (top right).
3. Click **Load unpacked** and pick this folder: `apps/extension`.
4. Pin "Job Copilot Saver" from the puzzle icon.

## Use
1. Open a job: a LinkedIn job (`/jobs/view/...` or the right-hand pane in search), a Naukri job page, or any careers page.
2. Click the extension. It fills Title / Company / Location / Description from the page.
3. Fix anything wrong. Tip: select the job description text on the page before opening the popup to use exactly that text.
4. Click **Save job**. It shows if the job is new, already saved, or the same as one found on a company board, plus your preference fit.

Saved jobs show in the dashboard with source **LinkedIn**, **Naukri** or **Saved page**, and you can filter by them.

### Hiring team
If the job page shows people ("Meet the hiring team", job poster, Naukri recruiter), the popup lists them with a checkbox each.
Ticked people are saved as **contacts** linked to the job (dashboard: Contacts, and "People at ..." on the job page).

### Save a person
Open a LinkedIn profile (`linkedin.com/in/...`) and click the extension. It fills name, headline and current company.
Pick who they are (recruiter, HR, hiring manager ...), add an email only if it is shown to you, and click **Save contact**.
**Email and phone:** click **Contact info** on the profile first, then open the extension: it fills the email and phone from that box.
LinkedIn shows them only for your **1st-degree connections who chose to share them**. Everyone else has no email on LinkedIn: use the work-email guess below.

### Save many people from a list page
Works on 3 LinkedIn pages: **My Network → Connections**, a **people search** (e.g. "talent acquisition Razorpay"), and a company's **People** tab.
1. Open the page and scroll until the people you want are loaded (or go to page 2, 3 ... of a search yourself).
2. Click the extension. It lists every person card on screen: name, headline, 1st / 2nd / 3rd, location, "Connected on" date.
3. Untick anyone you don't want, click **Save N people**. Do the next page the same way. Saving a page twice changes nothing.
4. "Also guess work emails" (on by default) builds a likely work email from the name + company (e.g. asha.rao@razorpay.com) and checks the company domain has a mail server. It is a **guess, not verified**, and nothing is sent. List pages never show real emails or phones.

It reads only what is already on your screen: no scrolling, no "next page" clicks, no requests to LinkedIn.
Connections page (or a 1st-degree badge) marks the person as "You know them". Company comes from " at X" / " @ X" in the headline or the search "Current:" line.
"LinkedIn Member" cards (name hidden by LinkedIn) can't be saved.

## Notes
- LinkedIn's User Agreement also bans copying member data with browser add-ons. This tool adds no traffic and runs only on your click, which keeps the account risk low, but it is not zero. Save people you plan to contact, not thousands.
- The hiring team, profile and list readers are guesses tested on mock pages only (Assumption until tried on real pages).
- LinkedIn and Naukri change their page layout often. If a field comes out empty, type it in and save; tell Claude which field failed so the selectors in `extract.js` can be updated.
- After editing any file here, click the reload icon on the extension card in `chrome://extensions`.
- API / dashboard addresses are in `config.js` (also update `host_permissions` in `manifest.json` if you change the port).
