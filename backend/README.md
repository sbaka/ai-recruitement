# Recruitment backend

FastAPI and SQLite handle application intake, candidate review, reply drafts, CV insights, and workflow execution. Start with the [repository setup guide](../README.md) for virtual environment creation, configuration, and service startup.

## Candidate review in the dashboard

The dashboard presents backend assessments and messages together for recruiter review. This example uses a sample applicant.

![Sample candidate assessment and conversation](../docs/upwork-screenshots/02-ai-candidate-review.jpg)

## Processing

The API stores each application before AI processing. It creates a fixed acknowledgment and sends it immediately if SMTP is configured. Without SMTP, it records the message only. Duplicate submissions for the same email and role return the existing application.

A background worker checks for pending tasks every three seconds while AI drafting is enabled. Candidate review, reply generation, and CV insights have separate statuses, attempt counters, and errors. New applications queue review and insights; reply generation is a separate action. A failed task requires a manual retry. Previous assessments and drafts survive a failed regeneration.

Review scores combine 70% CV match and 30% application-message relevance. An omitted message uses the CV score alone; a supplied message without an assessment leaves the combined score pending. Message tone does not contribute to the score. Scores support human review and do not accept or reject applicants.

The built-in mock works without provider credentials. Set `AI_API_KEY` and `CLOUDFLARE_ACCOUNT_ID` to use Cloudflare Workers AI, or set `AI_BASE_URL` and `AI_MODEL` for another OpenAI-compatible provider. See [.env.example](.env.example) for settings.

## Email and workflows

AI reply drafts require recruiter approval. Pause-sending and opt-out checks can hold approved replies. With `SMTP_HOST` empty, messages remain local records.

Workflows run on `application_received` or `review_completed`, with conditions and actions for email drafts, explicit automatic email, review flags, posting closure, and webhooks. Each workflow runs at most once per application and trigger. Dry runs evaluate steps without side effects. Run history records branch decisions and action results; failed actions do not retry automatically.

## API

`GET /` is a public health check. Routes under `/api` require `Authorization: Bearer <WORDPRESS_API_KEY>`. The secret must contain at least 32 characters. Interactive endpoint schemas are at `/docs` while the server is running.

| Routes | Purpose |
| --- | --- |
| `/api/applications` | Intake, listing, candidate details, review, insights, reply generation, approval, and opt-out |
| `/api/settings` | AI processing, sending, and simulated-data controls |
| `/api/workspace` | Job postings and company knowledge |
| `/api/workflows` | Definitions, dry runs, run history, and workflow-message approval |

The WordPress [bridge guide](../wordpress/README.md) documents the intake payload and field mapping. CV uploads accept PDF, DOC, or DOCX up to 5 MB; requests are capped at 8 MB. PDF and DOCX text can be extracted, while legacy DOC files have no text extraction. File checks validate format, not malware.

## Source layout

| Path | Purpose |
| --- | --- |
| `main.py` | App startup, schema initialization, worker lifecycle, health check |
| `controllers/` | HTTP endpoints |
| `services/` | Intake, AI, scoring, CV parsing, email, and workflow logic |
| `repositories/` | SQLite schema, connections, initial jobs, and company knowledge |
| `models/` | Request validation |
| `dependencies/auth.py` | Shared API-key authentication |
| `middleware/body_limits.py` | Request-size enforcement |
| `seed.py` | Fictional applicants and sample CV generation |
| `tests/` | Unittest suite with temporary databases and mocked external services |

## Data and checks

The default database is `backend/data/demo.sqlite3`. Set `DATABASE_PATH` to override it; relative paths resolve from the server working directory. The database holds applicant details, CV bytes and text, assessments, messages, settings, company knowledge, and workflow history. Keep it private and persistent.

Run these commands from the repository root:

```powershell
backend/.venv/Scripts/python.exe -m backend.seed
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -t .
```

The seed adds fictional fixtures without external AI calls or email. `python -m backend.seed --reset` deletes and rebuilds the configured database. Stop the server first and use it only when you intend to erase that data.

The tests mock external HTTP and SMTP. They do not verify a live AI provider, WordPress, or browser interaction. See the [hosting limitations](../README.md#before-hosting) before collecting real applications.
