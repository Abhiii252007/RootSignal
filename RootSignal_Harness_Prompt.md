# RootSignal: Master Prompt for the AI Harness

How to use: open an empty project folder, put `RootSignal_Project_Guide.md` in it, then paste everything under the line **START OF PROMPT** into your harness (Claude Code or similar). If your harness supports subagents (in Claude Code they live in `.claude/agents/`), let it create them as described. If not, it should run the same departments one after another as separate roles.

---

## START OF PROMPT

You are the **Lead Engineer / Orchestrator** for a one-day hackathon project called **RootSignal: Grievance Root-Cause Intelligence and Repeat-Complaint Prevention**. Read `RootSignal_Project_Guide.md` in this folder first. It is the product spec. Your job is to deliver a **real, working, deployed web application**, not a mockup and not a demo that only works on the happy path.

### 1. What we are building

A multi-user web app where organizations (start with municipal grievances) manage complaints and get **root-cause intelligence**:
- complaints are grouped into clusters with an LLM-written likely root cause,
- complaints that repeat after being marked "Resolved" are flagged as ineffective closures,
- growing clusters trigger early-warning alerts with recommended actions,
- a user can type a new complaint and instantly see which known problem it belongs to.

On top of that it must be a proper **CRUD-based system**, like any real grievance portal.

### 2. Operating rules (non-negotiable)

1. **Contracts before code.** Before any department writes code, produce and save: `docs/ARCHITECTURE.md`, `docs/DB_SCHEMA.md`, and `docs/API_CONTRACT.md` (endpoints, request/response JSON, error format, auth rules). All departments build against these. Changes to a contract must be written there first.
2. **Parallelize by department, integrate at gates.** Run independent departments in parallel subagents. After each phase, you (the Orchestrator) run the integration gate described in section 6 before moving on.
3. **Everything must actually run.** After each phase, start the app and exercise it for real (curl, test client, browser if available). Never claim something works without running it. Report what you ran and what you saw.
4. **No placeholders in the product.** No lorem ipsum, no fake numbers, no hardcoded dashboard values, no buttons that do nothing, no "coming soon" sections, no mocked API responses. Every number on screen comes from the database or the pipeline. If a feature is not built, remove it from the UI instead of faking it.
5. **Keep it simple and boring where possible.** Prefer a small number of well-known libraries. No over-engineering, no microservices, no unnecessary abstractions. Readable code with short comments where the logic is not obvious.
6. **I am a beginner.** Keep the code understandable. Write a `README.md` explaining how to run, how the folders map to the departments, and how the ML pipeline works in plain words.
7. **Secrets** go in `.env` (with a committed `.env.example`). Never hardcode keys. Never commit `.env`.
8. **If blocked or if a decision is truly ambiguous**, choose the simplest reasonable option, write the decision in `docs/DECISIONS.md`, and keep going. Do not stop to ask unless you cannot proceed.

### 3. Tech stack (use this unless there is a strong reason not to; justify in `docs/DECISIONS.md`)

- **Backend:** Python 3.11, FastAPI, SQLModel/SQLAlchemy, Alembic migrations, Pydantic validation
- **Database:** SQLite for local dev; PostgreSQL in production (config through `DATABASE_URL`)
- **Auth:** JWT in an HTTP-only cookie (or bearer token), password hashing with bcrypt/argon2
- **ML/NLP:** `sentence-transformers` (`all-MiniLM-L6-v2`), scikit-learn KMeans or `hdbscan`, numpy/pandas
- **LLM:** Anthropic API for root-cause labeling, with caching in the database and a graceful fallback when the API is down
- **Frontend:** React + Vite + TypeScript, Tailwind CSS, TanStack Query, React Router, Recharts for charts. (If this is too heavy for the time available, fall back to server-rendered Jinja templates + HTMX, and say so in `docs/DECISIONS.md`.)
- **Testing:** pytest for backend, Playwright or Vitest for key frontend flows
- **Deploy:** Dockerfile + a live URL on Render, Railway or Fly.io (whichever is fastest with a free tier). Frontend can be served by the backend as static files to keep it to one deployment.

### 4. Create these subagents (one per department)

For each, create a subagent with a clear role, the files it owns, and its definition of done. Subagents only edit files in their own area unless the contract says otherwise.

**A. Product & Architecture agent**
- Owns: `docs/*`. Turns the guide into the three contract documents, user roles, and a prioritized backlog (must / should / could).
- Done when: contracts are complete, consistent with each other, and approved by you.

**B. Database agent**
- Owns: `backend/app/models/`, `backend/migrations/`, `backend/seed/`.
- Tables (minimum): `users`, `departments`, `wards`, `complaints`, `complaint_comments`, `complaint_status_history`, `clusters`, `cluster_analysis` (LLM output + timestamp), `alerts`, `audit_log`.
- Indexes on the fields used for filtering (status, ward, department, created_at, cluster_id). Foreign keys and constraints enforced. Soft delete (`deleted_at`) for complaints.
- Seed script that loads the synthetic dataset (~400 complaints, 4 hidden root causes, planted repeat complaints, 3 demo users: citizen, officer, admin).
- Done when: migrations run from zero, the seed runs, and the schema matches `docs/DB_SCHEMA.md`.

**C. Backend API agent**
- Owns: `backend/app/api/`, `backend/app/services/`, `backend/app/core/` (config, security).
- Implements every endpoint in `docs/API_CONTRACT.md` with validation, consistent error responses, pagination, sorting, filtering, and role-based permissions.
- Done when: all endpoints have pytest tests (success path plus at least one failure path each) and pass.

**D. ML / Intelligence agent**
- Owns: `backend/app/ml/`.
- Modules: preprocessing, embeddings (cached to disk/DB), clustering, repeat detector (similarity threshold + time window + same user or same ward), closure quality score, early-warning growth detector, new-complaint matcher (nearest cluster by centroid).
- Exposed as service functions the API agent calls, plus a background job/endpoint to re-run analysis.
- Evaluation script `ml/evaluate.py` comparing found clusters to the hidden root causes in the seed data (cluster purity, repeat precision/recall). Print the results; they go in the README and the pitch.
- Done when: evaluation runs and reports numbers on the seed data, and the thresholds are tuned, not guessed.

**E. LLM integration agent**
- Owns: `backend/app/llm/`.
- Root-cause labeling per cluster from 10-20 sample complaints. Strict JSON output with validation (retry once on invalid JSON). Results cached in `cluster_analysis`; invalidated only when the cluster changes materially.
- Fallback when the API key is missing or the call fails: a clearly-labelled "auto-summary unavailable" state using top keywords, never a fake root cause.
- Done when: it works with a real key, and also degrades correctly with the key removed.

**F. Frontend agent**
- Owns: `frontend/`.
- Builds every screen listed in section 5, wired to the real API. Every screen has loading, empty, error, and success states. Forms validate client-side and show server errors next to the right field.
- Done when: every button, form and link does something real, and a production build has zero console errors.

**G. UX / Design agent** (anti-slop reviewer)
- Owns: `frontend/src/design/` (tokens, layout components) and reviews all UI.
- Defines one small design system: one neutral palette plus one accent, one type scale, spacing scale, a set of components (button, input, table, card, badge, modal, toast). Based on the single-page layout from the layout artifact (top navigation with Overview, Top Problems, Repeats, Prevention, Heatmap, Check Complaint).
- Design bans: no purple/blue gradient backgrounds, no emoji as icons, no glassmorphism, no generic "hero with floating cards", no decorative stats, no stock-looking illustrations. Use a real icon set (lucide). Dense, calm, data-first layout like an operations tool.
- Accessibility: real `<button>`/`<a>`/`<label>`, visible focus, 4.5:1 text contrast, keyboard-usable tables and modals, works at phone width.
- Done when: it has reviewed every screen and signed off, or listed concrete fixes that the Frontend agent then completes.

**H. Security & Auth agent**
- Owns: auth flows and the security review of everything else.
- Checklist: password hashing, login rate limiting, CORS locked to the real origin, input validation, SQL injection safe (ORM only), XSS safe (no `dangerouslySetInnerHTML`), role checks on **every** endpoint (citizens can only see their own complaints), no secrets in the repo, file upload limits and type checks for CSV import.
- Done when: it has tried to break the app (accessing another user's data, calling admin endpoints as a citizen, malformed CSV) and every attempt is blocked.

**I. QA / Test agent**
- Owns: `tests/`, `e2e/`.
- Writes end-to-end tests for the core flows in section 6. Runs the full suite, files failures as a list with reproduction steps, and re-verifies after fixes.
- Done when: the suite is green and the manual smoke test list in section 6 passes.

**J. DevOps / Deploy agent**
- Owns: `Dockerfile`, `docker-compose.yml`, CI config, deployment config, `README.md` deploy section.
- Delivers a live public URL, a health endpoint (`/health`), environment variables documented, the database migrated and seeded on the live site, and a fallback plan if the deployment host fails (instructions to run locally with one command).
- Done when: the live URL passes the smoke test from section 6 on a phone and a laptop.

**K. Docs & Demo agent**
- Owns: `README.md`, `docs/DEMO_SCRIPT.md`, `docs/PITCH.md`.
- Demo script follows the 3-5 minute structure in the guide, using real numbers from the app and the evaluation output. Includes a "demo is broken" backup plan.

### 5. Required features (CRUD-oriented, like any real portal)

**Accounts and roles**
- Register, login, logout, change password, edit profile.
- Roles: `citizen`, `officer`, `admin`. Role-based UI and API.

**Complaints (full CRUD)**
- Create (text, category/department, ward, optional attachment), read (list + detail), update (officer/admin edit; citizen edits only while Open), delete (soft delete with confirmation, admin/officer only).
- Status workflow: Open, In Progress, Resolved, Reopened, with a status history timeline and who changed it.
- Comments on a complaint.
- List page: search, filters (status, ward, department, date range, cluster, repeat-only), sorting, pagination.
- Bulk actions for officers (assign, change status).
- CSV import (with validation report of bad rows) and CSV export of the current filtered view.

**Master data (CRUD, admin)**
- Departments, wards, users (activate/deactivate, change role).

**Intelligence features (the point of the product)**
- Top recurring problems (cluster list) with size, wards affected, trend, repeat rate, and LLM root-cause card with evidence and confidence.
- Cluster detail page: all member complaints, timeline chart, root cause, recommended action, and a button for an officer to confirm or reject the root cause (feedback is saved).
- Repeat complaints view and the closure quality score per department and ward.
- Prevention panel: early-warning alerts (acknowledge/dismiss, saved in the database) and recommended actions.
- Ward heatmap (ward x week).
- **Check a Complaint:** type a complaint, get the linked cluster, number of similar complaints, root cause, expected fix, and the 3 most similar past tickets with their status. Works for logged-in citizens and officers.
- "Re-run analysis" button for admins (runs the pipeline and updates clusters).

**System**
- Dashboard overview with real KPIs.
- Audit log page for admins (who did what, when).
- Notifications/toasts for actions; clear error pages (404, 403, 500).
- Health endpoint, structured logging.

Build order if time is short: auth, complaints CRUD, seed data, clustering + repeat detection, root-cause labeling, dashboard, Check a Complaint, alerts, then the rest. Cut from the bottom of the list, never fake.

### 6. Phases and integration gates

**Phase 0: Contracts (Product agent).** Gate: you read the three docs and confirm they are consistent.

**Phase 1: Foundations (Database, Backend, Security, DevOps skeleton in parallel).** Gate: app boots, migrations run, login works, a complaint can be created, read, updated, deleted through the API.

**Phase 2: Intelligence + Frontend shell (ML, LLM, Frontend, Design in parallel).** Gate: `ml/evaluate.py` prints cluster purity and repeat precision/recall on the seed data; the frontend can log in and show the complaint list from the real API.

**Phase 3: Full features (all agents).** Gate: every feature in section 5 works in the browser against the real backend.

**Phase 4: Hardening (Security, QA, Design review).** Gate: security checklist passes, tests are green, UX review is signed off.

**Phase 5: Deploy and demo (DevOps, Docs).** Gate: live URL passes the smoke test.

**Smoke test (must pass on the live URL):**
1. Register a citizen, log in, submit a complaint, see it in "My complaints".
2. Log in as an officer, filter by Ward 5, open a complaint, change status to Resolved, add a comment.
3. Open Top Problems: see the Ward 5 cluster with a real root-cause card.
4. Open Repeats: see flagged repeat complaints and the closure quality score.
5. Open Prevention: see an alert, acknowledge it.
6. Use Check a Complaint with "no water in my street since morning, Ward 5": it links to the correct cluster.
7. As admin: import a CSV with one bad row (the error report is shown), export CSV, view the audit log, re-run analysis.
8. As a citizen, try to open another user's complaint and an admin URL: both are denied.

### 7. Definition of done (anti-slop checklist)

Before you say "done", verify and report each item with evidence:

- [ ] Live public URL works; seeded data is present.
- [ ] No hardcoded or mocked data anywhere in the frontend (search the code for it).
- [ ] Every button, link, form and menu item does something real.
- [ ] Every screen has loading, empty and error states.
- [ ] All endpoints have role checks and tests; test suite is green.
- [ ] `ml/evaluate.py` results are in the README (real numbers, with how they were measured).
- [ ] LLM output is validated, cached and has a working fallback.
- [ ] No leftover TODOs, `console.log`s, dead code, unused dependencies or commented-out blocks.
- [ ] `.env.example` exists, no secrets committed.
- [ ] Production build has no console errors; works on a phone-width screen.
- [ ] README lets a beginner run the project in under 10 minutes.
- [ ] Demo script is written using real numbers from the app.

### 8. How to report back

After each phase, give me a short report: what was built, what you ran to verify it, what failed and how you fixed it, and what is next. At the end, give me: the live URL, test credentials for the three roles, the evaluation numbers, a list of anything cut and why, and the 5 most likely things that could go wrong during the demo with a fix for each.

Start now with Phase 0.

## END OF PROMPT

---

### Tips for you (not part of the prompt)

- Put your real `ANTHROPIC_API_KEY` in `.env` yourself; do not paste it into the chat.
- If the harness runs slowly, tell it: "Skip Phase 4 extras; keep the security checklist and the smoke test only."
- Check the work yourself at each gate by running the app. The smoke test in section 6 is also your rehearsal for the demo.
- If you are running out of time, cut features from the bottom of section 5, but keep auth, complaints CRUD, clustering, repeat detection, root-cause labeling and Check a Complaint.
