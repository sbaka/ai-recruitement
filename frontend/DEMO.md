# Demo walkthrough

Start the services using the [setup guide](../README.md). Open the dashboard at http://localhost:3000 and the WordPress careers form at http://localhost:8080.

## Review an application

1. Submit the careers form with test details, consent, and `client-demo/sample-cv.pdf`.
2. Open the application in the dashboard and review its summary, score, CV evidence, and message assessment. CV insights run separately.
3. Generate a reply draft, edit it, and approve it. With `SMTP_HOST` empty, the backend records the message without sending email.
4. Try pausing sending or marking the applicant as opted out before approval. The backend holds the reply.

Submitting the same email for the same role again returns the existing backend application. The local WordPress inbox keeps its own copy of each submission.

## Pause AI processing

Turn AI drafting off and submit another application. The backend still stores and acknowledges it. Turn AI drafting back on to process pending tasks. A failed provider request requires a manual retry; the worker does not retry failures automatically.

## Try a workflow

Create a workflow from the Automations page, choose a trigger, and add conditions and actions. Use the simulation view to inspect what would happen for an existing application before enabling it. Email actions default to drafts; automatic sending is an explicit step setting.

## Sample data

Run `python -m backend.seed` from the repository root with the backend virtual environment active to add four fictional applicants. It does not duplicate fixtures, send email, or call an AI provider. Use the same `DATABASE_PATH` as the server.

The dashboard simulated-data switch hides seeded applicants without deleting records. To delete and rebuild the demo database, stop the backend and run `python -m backend.seed --reset`. This erases that database, including manually submitted applications, and does not clear the WordPress inbox.
