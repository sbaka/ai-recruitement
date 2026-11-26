# Local demo client website

This is the client side of your recruitment project: a real WordPress installation with a Contact Form 7 application form and a local submission inbox. Use it as the existing client website while you build your platform. It runs separately from frontend/ and backend/.

## Run

With Docker Desktop running, from the repository root:

~~~powershell
docker compose -f client-demo/compose.yaml up -d
docker compose -f client-demo/compose.yaml logs -f setup
~~~

Wait for setup to report that the form is ready. First startup downloads WordPress, MariaDB, and Contact Form 7. Later starts reuse the database, WordPress installation, form, and saved applications. Setup is idempotent and does not reset existing form edits. A failed first setup can be retried with docker compose -f client-demo/compose.yaml up setup.

- Application form: http://localhost:8080/
- WordPress admin: http://localhost:8080/wp-admin/
- Saved applications: http://localhost:8080/wp-admin/admin.php?page=client-demo-inbox
- Local login: demo / local-demo-password

Only localhost port 8080 is exposed. These credentials are for this local development fixture.

Stop with docker compose -f client-demo/compose.yaml down. This retains the database and site volumes. Do not add --volumes unless you intentionally want to erase the local site and all saved applications.

## What to test

1. Submit a form with test details and a PDF, DOC, or DOCX CV up to 5 MB.
2. Open Demo applications in WordPress admin. Check the saved field payload and download the CV.
3. Submit the same email and role twice. The client inbox intentionally keeps both submissions, each with its own source UUID. Your platform should eventually recognize that they belong to the same applicant/application.
4. Stop your own backend and submit again. This site never calls it, so acceptance and local storage remain available. Restart the backend and implement replay/polling from the saved source records.
5. Try missing fields, missing consent, an invalid email, and an invalid or oversized attachment. CF7 should reject the form without adding a saved application.

No real mail is sent. No AI, platform-side applicant creation, deduplication, webhooks, or automatic retries are implemented by this fixture. Those are the integration you are building. The previously created wordpress/northstar-applications bridge is not installed or activated here because its synchronous backend dependency does not match the outage-safe client fixture.

## Where to build your integration

Form settings: WordPress admin → Contact → Demo job application. The source template is wordpress/northstar-applications/form-template.txt; seed.php uses it only when initially creating the form. Editing the template file will not overwrite your saved form; edit the form in WordPress for iterative testing.

WordPress save logic: client-demo/plugin/client-demo.php, client_demo_capture(). It runs after CF7 validation/spam checks and copies the temporary CV before CF7 removes it. The field payload and base64 CV are inserted together in WordPress's MariaDB database. No public CV URL is created. CV downloads require an administrator session and nonce.

After the local record is saved, this hook provides an extension point:

~~~php
add_action('client_demo_application_saved', function ($local_id, $source_uuid, $payload) {
    // Enqueue your integration job here. Do not make form acceptance depend on backend availability.
}, 10, 3);
~~~

The hook runs only on the original save. Your implementation will also need a way to discover and retry older undelivered records after recovery. Store delivery state in your own table/columns; preserve the original saved payload. Use source_uuid as an event idempotency key, and keep that separate from email+role duplicate detection.

Source table: wp_client_demo_submissions. Columns: id, submission_uuid, form_id, email, role_id, payload (JSON), resume_name, resume_base64, saved_at (UTC). It belongs to the simulated client site, separate from your planned PostgreSQL platform database.

For CLI inspection:

~~~powershell
docker compose -f client-demo/compose.yaml run --rm --entrypoint wp setup db query "SELECT id, submission_uuid, email, role_id, saved_at FROM wp_client_demo_submissions ORDER BY id DESC LIMIT 20"
~~~

Inside the WordPress container, your host backend is reachable as http://host.docker.internal:8000 (provided your backend listens on an accessible interface). In a browser, use localhost:8000. Within a container, localhost means that container, not the Windows host.

Files:

- compose.yaml: WordPress + MariaDB + one-time setup service.
- setup.sh / seed.php: install the plugins and create the application form and page.
- plugin/client-demo.php: local submission persistence, admin inbox, CV download, extension hook.
- plugin/form-page.php: minimal form page; no marketing website to maintain.
- sample-cv.pdf: fictional test CV.

References: [WordPress Docker setup](https://docs.docker.com/reference/samples/wordpress/), [CF7 temporary file behavior](https://contactform7.com/file-uploading-and-attachment/).

## Verified locally

The Docker stack was started successfully. PHP syntax checks passed. Browser submissions, invalid email/consent/file rejection, corrected single-select role mapping, administrator login, authenticated CV download, and persistence across a repeated setup run were checked. Two fictional Alex Morgan submissions are provided for duplicate-detection testing.
