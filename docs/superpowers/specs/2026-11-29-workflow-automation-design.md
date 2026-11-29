# Workflow automation for the recruitment app: design

Status: implemented; UI revised with the user during the build. Date: 2026-11-29.

## Intent

HR wants Zapier/n8n-style automation, but only for this app: "when something happens and conditions hold, do something". The motivating example, set up per job posting:

- Score 70 or more: send the candidate a meeting invite with a link.
- Score below 70: flag the application so HR reviews it.
- When X candidates have scored 70 or more: close the posting.

The aim is less manual triage while keeping HR in control and able to see why anything happened.

## Goals

- Trigger → conditions → actions workflows, created and edited in the React dashboard ("Automations" page).
- Runs inside the existing FastAPI backend and its worker. No new service to deploy.
- Every run is logged per step, so "why did this posting close / who got an invite" is answerable.
- A "call webhook" action so n8n, Activepieces or anything else can be plugged in later.
- Safe by default: emails are created as drafts for HR approval unless a step is explicitly set to send automatically.

## Non-goals

- A drag-and-drop canvas, a catalogue of integrations (Slack, calendar booking), delays/schedules ("wait 2 days"), loops, per-user permissions, per-step retries.
- Changing how scores are computed (`services/scoring.py` is used as is).
- A full job-posting editor. Only closing and reopening a posting is added.

## Anti-goals (a failure even if it technically works)

- A candidate emailed without HR approval when the step was left at the default.
- A posting closed with no record of which workflow and which candidates caused it.
- The same workflow acting twice on the same application.
- A webhook outage or a bad rule breaking application intake or AI review.

## Constraints

- SQLite via `repositories/DAL.py` (schema created and migrated at startup with `ALTER TABLE` guards). The worker in `services/worker.py` is a single loop.
- Project policy: the AI only drafts, a person approves every reply, and failed AI calls are not retried automatically. Workflows follow the same no-automatic-retry rule.
- Existing sending rules apply to any email a workflow sends: applicant opted out, or "Pause sending" on, means the message is held, not sent.
- The dashboard is one large page (`frontend/src/routes/dashboard.tsx`, named pages such as "Overview", "Job postings"). `frontend` is a separate git repository (a submodule of this repo), so UI changes are committed there.
- No per-user login. The dashboard shares one API key, so anyone with the dashboard can edit workflows and webhook URLs.

## Approaches considered

1. **External tool (Activepieces or n8n).** Mature visual builder and integrations, but a second service to run, an editor outside the dashboard, no awareness of the approval rule, and counting qualified candidates needs extra API calls. n8n's licence is fair-code, not open source.
2. **Native engine in the backend with an editor in the dashboard.** One app, approval built in, but integrations must be built by us.
3. **Native engine plus a "call webhook" action. Chosen by the user (option C).** Same as 2, with one extra step type so external tools can be attached later without a rewrite.

## Design

### Workflow model

A workflow has: name, enabled flag, optional job posting scope (none = all postings), a trigger, and an ordered list of steps stored as JSON.

Triggers:
- `review_completed`: the AI candidate review finished and a combined score is available. This is the trigger for the motivating example.
- `application_received`: a new application was saved (no score yet, so score conditions are always false).

Steps are one of:
- **condition**: `if` (a group of comparisons joined by all/any), `then` steps, optional `else` steps. Conditions can nest.
- **action**: one of the actions below.

Condition fields in v1: `score` (combined 0–100 from `application_scoring`), `cv_score`, `message_score`, `message_flagged`, `source`, and `qualified_count` (number of applications for the same posting whose combined score is at or above a given threshold, including the current one). Operators: `>=`, `>`, `<=`, `<`, `=`, `!=`. A comparison on a missing value (for example `score` still pending) is false.

Actions in v1:
- `send_email`: subject and body templates with `{first_name}`, `{last_name}`, `{job_title}` and `{meeting_link}`; the meeting link is a plain URL typed into the step. Mode is `draft` (default, appears for HR approval) or `auto` (sent immediately, but still held for opted-out applicants or when "Pause sending" is on).
- `flag_for_review`: sets a flag and reason on the application, shown as a badge and a filter in the dashboard.
- `close_posting`: sets the posting's status to `closed` and records which workflow closed it and when. Closing is idempotent. Intake already rejects non-open postings.
- `call_webhook`: POST a JSON payload (event name, workflow, application, applicant, job, scores) to a URL, 10 second timeout, optional shared secret sent as an HMAC signature header. One attempt only.

### Execution

- When the worker finishes a review successfully (and after `create_application` for the other trigger), it calls the workflow runner for that application, after the review result is committed. A runner failure is caught and logged and never affects the review or intake.
- The runner loads enabled workflows matching the trigger and the posting, and evaluates each one independently.
- A workflow runs at most once per application and trigger (unique key on workflow, application, trigger). Re-reviewing an application does not run it again. If the score is still pending, no run is recorded, so the next completed review can run it.
- Steps run in order. A failing action is marked failed in the log, and the remaining steps still run; the run is marked "failed" if any step failed, otherwise "completed".
- Each run stores a per-step log: which branch was taken and what each action did (draft created, sent, held and why, webhook status code, posting closed).
- **Dry run:** the dashboard can evaluate a workflow against any existing application with no side effects and show which steps would fire.
- Candidates already in flight when a posting closes are still processed normally; closing only stops new intake.

### Data

New tables: `workflows` (id, name, enabled, job_posting_id nullable, trigger, definition JSON, created_at, updated_at) and `workflow_runs` (id, workflow_id, application_id, trigger, status, log JSON, started_at, finished_at; unique on workflow_id + application_id + trigger).
New columns, added with the existing guarded `ALTER TABLE` pattern: on `applications` an HR flag reason (nullable); on `job_postings` the closing workflow and closing time (nullable).

### API (all under the existing bearer-key check)

- `GET/POST /api/workflows`, `GET/PUT/DELETE /api/workflows/{id}`
- `GET /api/workflows/{id}/runs`, `GET /api/workflows/runs` (recent runs across all)
- `POST /api/workflows/{id}/dry-run` with an application id
- `PUT /api/workspace/jobs/{id}/status` to close or reopen a posting
- Existing list and detail endpoints also return the HR flag.

### Dashboard

The Automations list lives at `/dashboard/automations`, with name, posting, trigger, on/off switch, last run and run count. Selecting a workflow opens its own editor route at `/dashboard/automations/{id}`; `/new` starts a workflow. The editor fills the workspace with a scrollable canvas, compact numbered condition/action nodes, connector add buttons, visible Then/Else branches and zoom controls; the navigation becomes an icon rail while editing. Clicking a node opens a shadcn Drawer to configure it alongside the canvas on desktop (a modal drawer on mobile); Add node opens the same drawer to choose and configure a new node. Drawer changes are applied to the panel, then saved at workflow level. A Start from example button pre-fills the motivating workflow. Editor, Runs and Simulate tabs keep editing, per-step run history and side-effect-free testing on the workflow page. Back to workflows returns to the list. Unsaved workflow changes block navigation unless discarded. Job postings can be closed or reopened, and applications show the HR flag badge and filter. Existing dashboard styling and UI components are reused.

## Decided by the user

- Approach 3: native engine plus a webhook action.
- Workflow-style product (trigger, conditions, actions), scoped to this app only.
- The motivating example, per job posting: invite at 70 or more, review flag below 70, close the posting at X qualified candidates.

## Calls made by the assistant (open to correction)

- Emails default to "draft for HR approval"; automatic sending is a per-step switch.
- Revised during implementation by the user: workflows list → separate workflow editor route → node configuration in a shadcn Drawer → save, view runs, simulate, and return to the list. The definition remains a tree; nodes are arranged automatically, without drag-and-drop.
- The meeting link is a fixed URL typed into the step. There is no calendar integration.
- "70%" means the combined score of 70 or more out of 100.
- "X persons" counts applications that scored at or above the threshold, regardless of whether they accepted the meeting.
- Each workflow runs once per application and trigger. There is no re-run after a re-review.
- Workflow runs, flags and closings are all permanently logged. Closing is reversible from the Job postings page.
- Webhook failures are logged and not retried, in line with the project's no-automatic-retry policy.

## Left to the builder

- How a workflow-created email draft coexists with AI reply drafts. Today `worker.process_pending` deletes unsent `reply` drafts when a new reply is generated and `approve_reply` approves the latest one, so a workflow draft must not be deleted by that path and must be approvable on its own.
- Exact JSON shape of the definition and validation (reject unknown fields, cap steps and depth, cap template length).
- Whether the webhook needs a host allow-list. The first expected target is a self-hosted n8n on localhost, and the dashboard key already grants full admin, so a blocklist of private addresses would defeat the main use case.
- Testing with the existing unittest style, with no network (mock the webhook) and no real email. The frontend has no tests today.
