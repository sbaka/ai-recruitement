# AI recruitment assistant

A recruitment dashboard that connects a WordPress application form to AI-assisted candidate review. Recruiters can read CV evidence, review application scores, edit reply drafts, and build workflows for follow-up tasks.

This is a local demo with OnePeak branding and fictional applicants. It runs without an AI account or mail server: the built-in mock produces sample assessments, and the backend records messages without sending email.

## Screenshots

These screenshots show the demo workspace with sample applicant data.

### Job postings

Open roles and applicant counts in the recruiting workspace.

![Job postings in the recruitment dashboard](docs/upwork-screenshots/01-job-postings.jpg)

### Candidate review

Application scores, CV evidence, and reply review alongside the candidate conversation.

![Candidate review in the recruitment dashboard](docs/upwork-screenshots/02-ai-candidate-review.jpg)

### Automation workflow

A workflow with a review trigger, conditional branches, email, and posting actions.

![Automation workflow in the recruitment dashboard](docs/upwork-screenshots/03-automation-workflow.jpg)

### Workflow conditions

The condition editor compares CV and message scores before choosing a branch.

![Workflow conditions in the recruitment dashboard](docs/upwork-screenshots/04-workflow-conditions.jpg)

### Company knowledge

Company context, hiring guidance, and AI and sending controls.

![Company knowledge in the recruitment dashboard](docs/upwork-screenshots/05-company-knowledge.jpg)

## What it does

- Collects applications and CVs through WordPress and Contact Form 7, with duplicate detection by email and job.
- Generates candidate summaries, CV evidence, application-message assessments, and separate CV insights.
- Scores applications using 70% CV match and 30% message relevance. An omitted optional message uses the CV score alone.
- Lets recruiters edit and approve reply drafts, pause sending, and record applicant opt-outs.
- Runs workflows on application intake or completed review. Steps can branch on scores, flag candidates, close postings, create email drafts, or call webhooks.
- Shows workflow run history and supports dry runs before enabling a workflow.

AI-generated replies require human approval. Workflow email steps default to drafts but can explicitly enable automatic sending. Fixed application acknowledgments send immediately when SMTP is configured. Pause-sending and opt-out checks apply to replies and workflow emails.

## Project layout

| Directory | Purpose |
| --- | --- |
| [backend](backend/README.md) | FastAPI API, SQLite storage, AI worker, scoring, email, and workflows |
| [frontend](frontend/README.md) | React 19 dashboard with TypeScript, Vite, TanStack Router, and Tailwind CSS |
| [wordpress](wordpress/README.md) | Contact Form 7 bridge plugin that forwards applications to the API |
| [client-demo](client-demo/README.md) | Local WordPress and MariaDB fixture managed with Docker Compose |

```mermaid
flowchart TD
    Applicant[Applicant] --> Form[WordPress application form]
    Form --> Bridge[Contact Form 7 bridge plugin]
    Bridge --> API[FastAPI backend]
    API --> DB[(SQLite)]
    DB --> Worker[AI worker]
    Worker --> Results[Candidate review and CV insights]
    Results --> DB
    HR[Recruiter dashboard] <-->|Review applications and request drafts| API
    API --> Approval{Reply approved?}
    Approval -->|Yes| Rules{Sending allowed?}
    Rules -->|Yes| Email[SMTP delivery or local message record]
    Rules -->|No| Held[Hold reply]
```

Application storage does not depend on AI availability. Review, reply generation, and CV insights run as separate tasks. Failed AI tasks need a manual retry in the dashboard.

## Run locally

You need Python 3.10 or later and Node.js 22.12 or later. Docker Desktop with Compose is needed for the WordPress application form. Run the commands below from the repository root in PowerShell.

### 1. Start the backend

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
backend/.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated secret into `WORDPRESS_API_KEY` in `backend/.env`. Leave `AI_API_KEY` and `SMTP_HOST` empty to run with mock AI and recorded messages.

```powershell
backend/.venv/Scripts/python.exe -m backend.seed
backend/.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --env-file backend/.env
```

The seed adds four fictional applicants without sending email or calling an AI provider. Rerunning it does not duplicate them. The API health check is at http://localhost:8000/ and the interactive API docs are at http://localhost:8000/docs.

On macOS or Linux, create the same virtual environment with `python3` and use `backend/.venv/bin/python` for subsequent Python commands. Use `cp` to copy the environment example.

### 2. Start the dashboard

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. The Vite development proxy reads the shared key from `backend/.env` and adds it to API requests on the server.

### 3. Start the application form

In a third terminal, from the repository root:

```powershell
docker compose --env-file backend/.env -f client-demo/compose.yaml up -d
docker compose --env-file backend/.env -f client-demo/compose.yaml logs -f setup
```

Wait for setup to report "Backend connected", then open http://localhost:8080. Submit an application with `client-demo/sample-cv.pdf` and review it in the dashboard. WordPress admin is at http://localhost:8080/wp-admin/ with the local demo login `demo` / `local-demo-password`.

Stop WordPress with:

```powershell
docker compose --env-file backend/.env -f client-demo/compose.yaml down
```

This keeps the Docker volumes. See the [demo walkthrough](frontend/DEMO.md) and [WordPress fixture guide](client-demo/README.md) for more detail.

## Configuration

Copy [backend/.env.example](backend/.env.example) to `backend/.env` and keep real values out of Git.

| Variable | Purpose |
| --- | --- |
| `WORDPRESS_API_KEY` | Shared secret of at least 32 characters for API access |
| `DATABASE_PATH` | Optional SQLite path; defaults to `backend/data/demo.sqlite3` |
| `AI_API_KEY` | Optional provider token; empty selects the built-in mock |
| `CLOUDFLARE_ACCOUNT_ID` | Account used for Cloudflare Workers AI |
| `AI_MODEL` | Model identifier; the example supplies a Cloudflare model |
| `AI_BASE_URL` | Optional OpenAI-compatible provider URL that overrides the Cloudflare URL |
| `SMTP_HOST` | Mail server; empty records messages without delivery |
| `SMTP_PORT`, `SMTP_SECURITY` | Mail port and transport: `starttls`, `ssl`, or `plain` |
| `SMTP_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Sender and mail credentials |

Configuring a live AI provider sends extracted CV and application text to that provider. Configuring SMTP enables real email delivery.

The local WordPress setup copies the shared key into its server configuration. For an existing site, follow the [bridge installation guide](wordpress/README.md). Role IDs in the form must match the backend job IDs.

## Development checks

From the repository root:

```powershell
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -t .
cd frontend
npm run build
npm run check
```

Backend tests use temporary databases and mocked external services. They do not send real email or call a live AI provider. WordPress integration and dashboard interaction need manual checks.

## Before hosting

The demo uses one shared API key and has no individual recruiter accounts. A production deployment needs user authentication and authorization, HTTPS, and a server-side API proxy. The Vite development proxy is not part of the static frontend build.

SQLite holds applicant details and CV files. Keep it outside public assets, and plan backups, retention, and access controls before collecting real applications. The local WordPress fixture uses fixed development credentials and is bound to localhost.

Inbound applicant email is not implemented. AI scores support recruiter review; the model does not make hiring decisions. Webhook steps can send applicant data to configured URLs, so restrict workflow editing and review destinations before enabling them.
