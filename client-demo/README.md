# Local demo client website

This is the client's careers site: a real WordPress installation with a Contact Form 7 application form and a local submission inbox. It is the only application form in the demo. Each submission is saved in WordPress and also forwarded to the recruitment backend (`../backend`) by the `northstar-applications` bridge plugin from `../wordpress`. HR then reviews it in the dashboard (`../frontend`). See the [root README](../README.md) for how the folders relate.

## Run

You need Docker Desktop, and the backend set up with a `backend/.env` that contains `WORDPRESS_API_KEY` (32+ characters, see [backend/README.md](../backend/README.md)). Start the backend first (port 8000), then from the repository root:

~~~powershell
docker compose --env-file backend/.env -f client-demo/compose.yaml up -d
docker compose --env-file backend/.env -f client-demo/compose.yaml logs -f setup
~~~

`--env-file backend/.env` hands the shared API key to setup. Only `WORDPRESS_API_KEY` reaches the containers; the other values in that file are not used. In VS Code, the launch configuration "Client WordPress (Docker, :8080)" runs these two commands, and "Full demo" starts the backend, the dashboard and WordPress together.

Wait for setup to report "Backend connected". If it prints a WARNING instead, the key was missing or too short: the form still saves submissions locally but does not reach the backend. First startup downloads WordPress, MariaDB, and Contact Form 7. Later starts reuse the database, WordPress installation, form, and saved applications. Setup is idempotent and does not reset existing form edits. A failed first setup can be retried by running the same `up -d` command again.

- Application form: http://localhost:8080/
- WordPress admin: http://localhost:8080/wp-admin/
- Saved applications (WordPress's own copy): http://localhost:8080/wp-admin/admin.php?page=client-demo-inbox
- Local login: demo / local-demo-password

Only localhost port 8080 is exposed. These credentials are for this local development fixture.

Stop with `docker compose --env-file backend/.env -f client-demo/compose.yaml down`. This retains the database and site volumes. Do not add --volumes unless you intentionally want to erase the local site and all saved applications.

## How a submission flows

1. The applicant submits the Contact Form 7 form. CF7 validates it (required fields, consent, email, CV type and size).
2. `plugin/client-demo.php` saves the fields and the CV into WordPress's MariaDB (`wp_client_demo_submissions`). This is the client's own copy.
3. `northstar-applications` (from `../wordpress`) sends the application to the backend, `POST http://host.docker.internal:8000/api/applications`, with the shared API key. The backend stores it, sends the acknowledgment, and the AI drafts a reply for HR.
4. The applicant sees "Thank you. Your application has been received." If the same email already applied for the same role, they see "We already have your application for this role."

The plugin order matters: the local save runs first, then the bridge. Setup activates both and writes `NORTHSTAR_API_URL`, `NORTHSTAR_API_KEY`, `NORTHSTAR_ALLOW_HTTP` and `NORTHSTAR_CF7_FORM_ID` into `wp-config.php` (a local development fixture only; the real site setup is in [../wordpress/README.md](../wordpress/README.md)).

The backend is called while the applicant waits. If it is down or the key is wrong, the applicant sees "We could not save your application. Please try again." and WordPress still keeps its own copy of that attempt. Retrying after the backend is back is safe: the backend never creates a second application for the same email and role.

## What to test

1. Submit a form with test details and a PDF, DOC, or DOCX CV up to 5 MB. Open http://localhost:3000/dashboard: the application appears within a few seconds, first as "Saved · waiting for AI" and then as "Draft ready".
2. Open Demo applications in WordPress admin. Check the saved field payload and download the CV.
3. Submit the same email and role twice. The WordPress inbox intentionally keeps both submissions, each with its own source UUID. The backend keeps one application and the applicant is told they already applied.
4. Switch "AI drafting" off in the dashboard and submit again. The application is saved and acknowledged, and is drafted when the AI is switched back on.
5. Stop the backend and submit. The applicant sees an error and nothing reaches the backend. Restart it and submit again.
6. Try missing fields, missing consent, an invalid email, and an invalid or oversized attachment. CF7 should reject the form without adding a saved application.

No real mail is sent unless SMTP is configured in `backend/.env`. This fixture does no AI or deduplication itself; the backend does. There is no automatic retry or replay of failed deliveries yet.

## Where things are

Form settings: WordPress admin → Contact → Demo job application. The source template is ../wordpress/northstar-applications/form-template.txt; seed.php uses it only when initially creating the form. Editing the template file will not overwrite your saved form; edit the form in WordPress for iterative testing. The field names and the role values must stay as in the template, because the bridge and the backend expect them.

WordPress save logic: plugin/client-demo.php, client_demo_capture(). It runs after CF7 validation/spam checks and copies the temporary CV before CF7 removes it. The field payload and base64 CV are inserted together in WordPress's MariaDB database. No public CV URL is created. CV downloads require an administrator session and nonce.

After the local record is saved, this hook provides an extension point for other integrations:

~~~php
add_action('client_demo_application_saved', function ($local_id, $source_uuid, $payload) {
    // For example, enqueue a delivery job here.
}, 10, 3);
~~~

The hook runs only on the original save. If you later want delivery that survives a backend outage, store delivery state in your own table/columns, preserve the original saved payload, retry undelivered records, and use source_uuid as an event idempotency key (separate from the backend's email + role duplicate detection).

Source table: wp_client_demo_submissions. Columns: id, submission_uuid, form_id, email, role_id, payload (JSON), resume_name, resume_base64, saved_at (UTC). It belongs to the simulated client site, separate from the backend's SQLite database (backend/data/demo.sqlite3).

For CLI inspection:

~~~powershell
docker compose --env-file backend/.env -f client-demo/compose.yaml run --rm --entrypoint wp setup db query "SELECT id, submission_uuid, email, role_id, saved_at FROM wp_client_demo_submissions ORDER BY id DESC LIMIT 20"
~~~

Inside the WordPress container, the backend is reachable as http://host.docker.internal:8000. With Docker Desktop this works even though the backend listens only on 127.0.0.1 (the default). On Linux without Docker Desktop, start the backend with `--host 0.0.0.0` (this exposes the API on your network; it is protected only by the key). In a browser, use localhost:8000. Within a container, localhost means that container, not the host.

Files:

- compose.yaml: WordPress + MariaDB + one-time setup service. Mounts both plugins into WordPress.
- setup.sh / seed.php: install and activate the plugins, create the application form and page, and connect the bridge to the backend.
- plugin/client-demo.php: local submission persistence, admin inbox, CV download, extension hook.
- plugin/form-page.php: minimal form page; no marketing website to maintain.
- sample-cv.pdf: fictional test CV for manual submissions.

References: [WordPress Docker setup](https://docs.docker.com/reference/samples/wordpress/), [CF7 temporary file behavior](https://contactform7.com/file-uploading-and-attachment/).

## Verified locally

Checked against the running Docker stack and the backend:

- Setup activates both plugins and writes the four constants; the API key is not printed in the setup log.
- A form submission with a CV through Contact Form 7's REST endpoint created an application in the backend (source `wordpress:cf7:5`, CV text extracted, AI draft generated), with the role sent correctly from the single-select field.
- Repeating the same email and role returned the "already applied" message, and the backend kept one application.
- A submission without a CV was rejected by the form and never reached the backend.
- The backend was reachable from the container while listening only on 127.0.0.1.

Not tested: a browser submission (the REST endpoint was used), the backend-down error message, real SMTP, and a real AI provider.
