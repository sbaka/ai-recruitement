# AI recruitment assistant (demo)

A recruiting team already has a WordPress careers site. This project sits behind it: it receives each application, reads the CV with an AI, drafts a reply, and lets a human approve it before anything is sent.

The AI only drafts. A person approves every reply.

## The four folders

| Folder | What it is | Port |
| --- | --- | --- |
| `client-demo/` | The client's careers site, simulated: real WordPress + Contact Form 7 in Docker. This is the **only application form**. See [client-demo/README.md](client-demo/README.md). | 8080 |
| `wordpress/` | `northstar-applications`, the WordPress plugin that sends each form submission to the backend. See [wordpress/README.md](wordpress/README.md). | - |
| `backend/` | The platform. FastAPI + SQLite. Receives applications, runs the AI worker, serves the HR dashboard API. See [backend/README.md](backend/README.md). | 8000 |
| `frontend/` | The **HR dashboard** (React). See [frontend/DEMO.md](frontend/DEMO.md). | 3000 |

## How it fits together

WordPress is the client's website and only the front door. It does not run the AI or send replies. Everything after the form submit happens in `backend/`.

```
 Applicant
    |  fills in the form
    v
 WordPress (client-demo/, Contact Form 7)
    |  1. saves its own copy (client-demo plugin)
    |  2. northstar-applications plugin (wordpress/) calls:
    |       POST /api/applications   Authorization: Bearer <WORDPRESS_API_KEY>
    |       JSON: name, email, role_id, consent, CV as base64 ...
    v
 backend/  ---> SQLite (applicants, applications, messages)
    |   - saves the application, sends the fixed acknowledgment
    |   - AI worker drafts summary, match score and reply (Cloudflare Workers AI, or a built-in mock)
    v
 frontend/ dashboard (HR reviews, edits, approves)  --->  reply email (SMTP) to the applicant
```

The plugin calls the backend while the applicant waits. If the backend is down, the applicant sees an error and can retry; the backend never creates a second application for the same email and role.

What the two sides must agree on:

- **API key.** `WORDPRESS_API_KEY` in `backend/.env` must equal `NORTHSTAR_API_KEY` in WordPress's `wp-config.php`. Minimum 32 characters, kept server-side only. The demo setup copies it for you (the dashboard's dev server also reads it from `backend/.env`).
- **Role ids.** `product-designer`, `frontend-engineer`, `talent-partner`. They are defined in `JOBS` in `backend/repositories/consts.py` and used as the select values in `wordpress/northstar-applications/form-template.txt`. The backend rejects unknown roles.
- **Field names.** The plugin maps Contact Form 7 fields (`first-name`, `your-email`, `role-id`, `your-cv`, ...) to the API fields (`first_name`, `email`, `role_id`, `resume_base64`, ...). The mapping is in the [WordPress README](wordpress/README.md).

## Run the demo

You need Python 3 with a `backend/.venv`, Node, and Docker Desktop. PowerShell, from the repo root.

1. **Backend.**

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env        # set WORDPRESS_API_KEY to 32+ random characters
cd ..
backend\.venv\Scripts\python.exe -m backend.seed --reset     # four fake applicants
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000 --env-file backend/.env
```

2. **Dashboard.** In a second terminal: `cd frontend; npm install; npm run dev`, then open http://localhost:3000.
3. **WordPress.** In a third terminal, from the repo root:

```powershell
docker compose --env-file backend/.env -f client-demo/compose.yaml up -d
docker compose --env-file backend/.env -f client-demo/compose.yaml logs -f setup   # wait for "Backend connected"
```

Then apply for a role at http://localhost:8080 (a sample CV is in `client-demo/sample-cv.pdf`) and watch it appear in the dashboard.

In VS Code, the launch configuration "Full demo (backend + dashboard + WordPress)" starts all three; "Reset demo data" runs the seed; "Client WordPress: stop" stops the containers.

The "outage demo" (AI off, application still saved, then drafted when the AI returns) is a short script in [frontend/DEMO.md](frontend/DEMO.md).

## AI

Without `AI_API_KEY` the backend uses a built-in mock AI (offline). For a real model it uses Cloudflare Workers AI: set `AI_API_KEY` (a Cloudflare API token with the Workers AI permission) and `CLOUDFLARE_ACCOUNT_ID` in `backend/.env`. Details in [backend/README.md](backend/README.md).

## Tests

```powershell
backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -t .
```

The tests use temporary databases, a mock AI and mocked SMTP and HTTP. They send no email and call no AI provider. They do not cover WordPress or the dashboard.

## Demo shortcuts (not production)

- The HR dashboard uses the same shared API key as WordPress. There is no per-user login.
- Inbound email (applicant replies) is not implemented.
- SQLite on one machine. The company is fictional ("Northstar").
- The WordPress site is a local Docker fixture with fixed credentials.
