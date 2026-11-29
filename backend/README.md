# Recruitment backend (demo)

FastAPI + SQLite. Applications are saved first; an AI worker drafts a reply later; a human approves it in the HR dashboard.

```
WordPress form  ->  POST /api/applications  ->  saved + acknowledgment (fixed template)
                                                   |
                      AI worker (every 3 s, only while "AI drafting" is on)
                                                   v
                      summary + match score + draft reply  ->  HR edits and approves  ->  sending rules  ->  sent / held
```

If the AI is off or failing, applications are still accepted and stay `saved`. They are drafted as soon as the AI is back.

Applications are submitted by the WordPress plugin in [../wordpress](../wordpress/README.md) (the demo site is in [../client-demo](../client-demo/README.md)); HR works in the dashboard in `../frontend`. See the [root README](../README.md) for how the pieces fit.

## Code layout

```
main.py                    app, startup (creates tables, starts the AI worker), error handler, GET / health check
controllers/               HTTP routes only: applications.py, settings.py
services/applications.py   intake, CV validation, approve / regenerate / opt-out
services/worker.py         background loop that drafts replies (every 3 s)
services/ai.py             real model call (OpenAI-compatible) and the offline mock
services/cv.py             plain text from PDF / DOCX for the AI
services/emailing.py       SMTP sending
services/settings.py       the two dashboard switches
repositories/DAL.py        SQLite schema and connection
repositories/consts.py     JOBS, KNOWLEDGE (company notes), limits, default settings
models/                    request bodies (Application, ApproveIn, OptOutIn, SettingsIn)
dependencies/auth.py       Bearer key check
middleware/body_limits.py  rejects POST bodies over 8 MB
seed.py                    demo applicants and the sample CV
tests/                     unittest suite
```

Tables: `job_postings`, `applicants` (one per email), `applications` (one per applicant and role, holds the CV bytes, extracted text and AI results), `messages` (acknowledgments and replies), `company_knowledge`, `settings`. The SQLite file is `backend/data/demo.sqlite3` unless `DATABASE_PATH` is set.

## Application status

| Status | Meaning |
| --- | --- |
| `saved` | Stored, waiting for the AI worker (also the state while the AI is off or retrying). |
| `drafted` | Summary, score and draft reply are ready for a human. |
| `approved` | A human approved but the reply was held (opted out, sending paused) or email delivery failed. Approve again later. |
| `sent` | The reply was approved and sent (or recorded, when SMTP is not configured). |
| `failed` | The AI failed 10 times in a row (`MAX_AI_ATTEMPTS`). Use Regenerate to queue it again. |

## Run it (PowerShell, from the repo root)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env        # then set WORDPRESS_API_KEY (32+ characters)
cd ..
backend\.venv\Scripts\python.exe -m backend.seed --reset     # four fake applicants
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000 --env-file backend/.env
```

Then in another terminal: `cd frontend; npm run dev`, and open the HR dashboard at http://localhost:3000. To submit new applications, start the WordPress demo site ([../client-demo](../client-demo/README.md), http://localhost:8080).

The dashboard dev server forwards `/api` to the backend and adds the API key itself (read from `backend/.env`), so the key never reaches browser code. If the backend runs on another port, start the frontend with `API_URL=http://127.0.0.1:8001`.

`python -m backend.seed --reset` deletes the demo database and recreates it, so you can repeat the demo.

## AI

Without `AI_API_KEY` the built-in **mock** AI is used (it counts job-requirement words found in the CV). It works offline and is labelled "built-in mock AI" in the dashboard. For a real model, use Cloudflare Workers AI: set `AI_API_KEY` (a Cloudflare API token with the "Workers AI" permission) and `CLOUDFLARE_ACCOUNT_ID` in `.env`. The backend then calls `https://api.cloudflare.com/client/v4/accounts/<account id>/ai/v1/chat/completions` with `AI_MODEL`, default `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. Any other OpenAI-compatible provider also works: set `AI_BASE_URL` (it takes priority over the account ID) and `AI_MODEL`. If `AI_API_KEY` is set but neither the account ID nor `AI_BASE_URL` is, the application shows the error `AIConfigError` and is retried. The automated tests check the request sent to Cloudflare with a mocked HTTP call; none calls a live model, so try one real application after you add your token.

The AI only drafts. A person must approve every reply. Edit the company notes it may use in `repositories/consts.py` (`KNOWLEDGE`) and the jobs in `JOBS`. These are copied into the database at startup only if missing: new job ids are added, but changes to an existing job or to the notes are ignored once the database exists. Run `python -m backend.seed --reset` to apply them to a demo database.

The CV text sent to the AI comes from `services/cv.py`: PDF and DOCX are read, old `.doc` files give no text (the application is still accepted, and the mock AI scores it 0 / unclear).

## Sending

Leave `SMTP_HOST` empty and replies and acknowledgments are only recorded (visible in the dashboard conversation). Set the SMTP variables in `.env` to send real email. Sending rules checked at approval time: the applicant has not opted out, and "Pause sending" is off. Otherwise the reply is held.

## API

`GET /` returns `{"status": "ok"}` with no key. Everything under `/api` needs `Authorization: Bearer <WORDPRESS_API_KEY>`. A missing or wrong key gives 401. If the key is unset or shorter than 32 characters the API answers 503, so it never runs open.

- `POST /api/applications`: the WordPress contract. Body fields: `first_name`, `last_name`, `email`, `role_id`, `phone`, `portfolio`, `message`, `consent` (must be `true`), `source`, `resume_name`, `resume_base64` (PDF, DOC or DOCX, up to 5 MB). Returns 201 `{"status": "created", ...}` or 200 `{"status": "duplicate", ...}`, with `applicant_id` and `application_id`. Errors: 422 (validation, unknown role, bad CV), 413 (body over 8 MB).
- `GET /api/applications` (list, newest first), `GET /api/applications/{id}` (detail with the message thread).
- `POST /api/applications/{id}/approve` with `{"body": "..."}`: returns `{"status": "sent"}`, `{"status": "held", "reason": ...}` or `{"status": "failed", ...}`. 409 if there is no reply waiting.
- `POST /api/applications/{id}/regenerate`: deletes the unsent reply and re-queues the application (409 if already sent).
- `POST /api/applications/{id}/opt-out` with `{"opted_out": true}`.
- `GET /api/settings`, `PUT /api/settings` with `{"ai_enabled": false, "automation_paused": false}` (either key optional). The response also has `ai_mode`: the model name, or `mock`.

Environment variables are listed in `.env.example`: `WORDPRESS_API_KEY`, `DATABASE_PATH`, `AI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `AI_MODEL`, `AI_BASE_URL` (optional), and the `SMTP_*` settings.

## Tests

From the repo root: `backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -t .` (20 tests; no network, no real email).

Demo shortcuts (not production): the dashboard shares the integration key, there is no per-user login, and inbound email is not implemented.

### AI retry policy

Each queued application gets one AI attempt. Failures stop immediately and require the dashboard’s **Retry drafting** button for another attempt. There are no automatic retries or scheduled retries. Existing queued retries are cancelled on startup; new applications still receive their initial draft when AI drafting is enabled.

### Separate AI tasks

New applications queue candidate review only. `POST /api/applications/{id}/review` explicitly reruns the summary, evidence and message assessment without touching replies. `POST /api/applications/{id}/generate-reply` creates an email draft without rescoring or re-reviewing the applicant. The legacy `/regenerate` route now queues reply generation only. Both tasks make at most one provider attempt per queue request, keep their own errors, and require manual retry. Existing drafts are retained if regeneration fails; nothing is sent until approval.

### Application scoring

The list and detail APIs return the same `scoring` breakdown, calculated in `services/scoring.py`: 70% CV match plus 30% application-message relevance, rounded to the nearest whole point. For example, CV 90 and message 12 produce 67/100. Message relevance below 50 is flagged for human review. The provider explains relevance using the submitted text; filler, incoherent or unrelated content should receive a low relevance score. Language, grammar, writing style and brevity are not penalties.

An omitted optional message uses the CV score alone. A supplied message without a valid message score leaves the combined score pending; older and mock assessments never receive an invented number. Startup adds a nullable `message_review_score` column without replacing old results. A failed re-review preserves previous scores. Supplied messages incorrectly marked `not_provided` are shown as needing review; a fresh provider response making that claim is rejected. These scores do not accept or reject applicants or change approval and sending rules.

CV insights are a separate queued job, so they can never block the assessment. New applications queue the review and the insights independently; each has its own prompt, request, status (`insights_status`), attempt counter and error (`insights_ai_error`). A failed insights run leaves the score, summary and message check untouched, and a failed review leaves the insights untouched. `POST /api/applications/{id}/insights` re-queues only the insights (409 if already queued or running) and a failed retry keeps the previous result. Older applications start as `idle`, or `completed` if a result is stored.

The insights return optional `cv_insights`: explicitly stated professional years, latest dated CV activity, listed projects, message text sentiment with qualitative AI confidence, and gaps to clarify with follow-up questions. Extracted facts must cite verbatim CV excerpts; assessed sentiment must cite the submitted message. Source checks reject excerpts absent from the text sent to the provider. Confidence is AI-reported, not a calibrated probability. Sentiment, confidence, and chronology gaps do not change the application score. Quote checks compare after normalizing typographic punctuation (en and em dashes, curly quotes, non-breaking spaces), so `2022 – aujourd’hui` matches `2022 - aujourd'hui`. A gap's `evidence` may be empty because a gap is something the CV lacks. Older and mock applications return null until the insights job runs. Startup adds the nullable JSON-text `cv_insights` column plus the `insights_*` columns.


### Workflow automations

Open the dashboard's Automations page to create a workflow. Workflows start disabled; email actions default to drafts for HR approval. Enable a workflow to handle future `application_received` or `review_completed` events. Re-reviewing an application never replays a workflow. Simulations make no changes and do not consume events.

The authenticated API exposes `/api/workflows` CRUD, `/api/workflows/{id}/runs`, `/api/workflows/runs`, and `POST /api/workflows/{id}/dry-run` with `application_id`. Approve an individual workflow draft using `POST /api/workflows/messages/{message_id}/approve` with `body`. Workflow drafts are separate from AI reply drafts and survive reply regeneration. Both automatic workflow email and manual approval respect opt-out and Pause sending. If SMTP is unconfigured, workflow email is held.

Definitions have a `steps` array. A condition has `type: "condition"`, `if: {mode: "all" | "any", comparisons: [{field, operator, value, threshold?}]}`, `then` and optional `else` arrays. Actions have `type: "action"`, an `action` name, and that action's configuration. Definitions reject unknown fields, exceed neither 100 steps nor five nested branch levels, and only support the documented template placeholders.

Webhook requests POST JSON once, use a 10-second timeout, and do not follow redirects. Local/private URLs are supported for self-hosted n8n. An optional shared secret produces `X-Workflow-Signature: sha256=<hex HMAC-SHA256 of the exact request body>`. Shared secrets and response bodies are excluded from run logs. Deleting a workflow disables it and removes it from the list while preserving its audit history.

Close/reopen postings with `PUT /api/workspace/jobs/{id}/status` and `{"status":"closed"}` or `{"status":"open"}`. Startup creates the workflow tables and migrates the flag and closing columns automatically. Interrupted runs are marked failed and never retried automatically.
