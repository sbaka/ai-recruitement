# WordPress application integration

This adds a real submission path alongside the existing browser-only React demo. It uses Contact Form 7, a small bridge plugin, and the existing FastAPI backend. No live WordPress site or SMTP account is connected by these source changes.

## Start the backend

From the backend directory in PowerShell:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Generate a secret and paste it into WORDPRESS_API_KEY in .env:
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --env-file .env
~~~

Keep the API key on the servers. Use the same secret in WordPress. The supplied placeholder must be replaced. The backend uses SQLite at DATABASE_PATH (relative paths resolve from the working directory); preserve that database across restarts and deploys. For a hosted WordPress site, host this API at a reachable HTTPS address. localhost only works when WordPress and the backend share a host/network. Bind a deployed server appropriately behind your HTTPS reverse proxy.

## Install the bridge

1. Install and activate Contact Form 7 in WordPress.
2. Copy the northstar-applications folder beside this README into wp-content/plugins/ and activate Northstar Application Bridge. You can also zip that folder and upload it in Plugins → Add New → Upload Plugin.
3. Create a Contact Form 7 form using form-template.txt, or adapt an existing form using the field mapping below. Copy the form's numeric ID.
4. Add these constants to wp-config.php before WordPress is loaded:

~~~php
define('NORTHSTAR_API_URL', 'https://your-recruitment-api.example.com');
define('NORTHSTAR_API_KEY', 'the-same-random-secret-as-WORDPRESS_API_KEY');
define('NORTHSTAR_CF7_FORM_ID', 123);
~~~

For local development over HTTP only, also set NORTHSTAR_ALLOW_HTTP to true. Leave it unset on a hosted site. Outbound requests do not follow redirects, and HTTPS certificate verification stays enabled.

5. Embed the generated Contact Form 7 shortcode on your careers page. In Additional Settings add acceptance_as_validation: on for inline consent errors. Update the form's consent wording to match the site's privacy information.

The bridge runs after CF7 validation and spam checks, while the temporary uploaded CV still exists. A backend failure aborts CF7 completion and tells the applicant to retry. A successful save skips CF7's own mail for this form so the backend owns acknowledgments. Other CF7 forms retain their normal behavior. Avoid demo_mode: on on the connected form; use the supplied React demo for browser-only testing. Contact Form 7 and any separate storage plugin retain their own settings and may store additional copies.

## Adapt an existing form

Default field names are first-name, last-name, your-email, role-id, your-phone, portfolio, your-message, application-consent, and your-cv. Map existing names in your theme or a small custom plugin:

~~~php
add_filter('northstar_application_fields', function ($fields, $form) {
    $fields['email'] = 'candidate-email';
    $fields['resume'] = 'candidate-cv';
    return $fields;
}, 10, 2);
~~~

The consent field must submit 1 when accepted (CF7 acceptance does). Use the stable role values product-designer, frontend-engineer, or talent-partner. For a page dedicated to one role, replace the role selector with a hidden role-id field. Update DEFAULT_ROLES in backend/main.py to configure your own vacancies. The API rejects unknown roles.

For another form plugin, call northstar_forward_application($payload) from its validated server-side submission hook. The JSON payload uses first_name, last_name, email, role_id, phone, portfolio, message, consent (boolean), source, resume_name, and resume_base64. The helper returns a result or WP_Error. Do not call it from public JavaScript or include the secret in a page.

## Applicant records and duplicates

POST /api/applications requires Authorization: Bearer <secret>. It returns 201 with status created or 200 with status duplicate, plus applicant_id and acknowledgment state. Email is trimmed, validated, and lowercased. A UNIQUE(email, role_id) constraint and transaction enforce one application per email and vacancy even during concurrent requests. Different vacancies may receive separate applications. Changed CVs submitted for the same email and role do not overwrite an existing application. After a network timeout, retrying safely returns the existing record.

Applicant details, consent timestamp, source, CV filename, and CV bytes are saved in the private SQLite database. No public listing or download endpoint is exposed. Documents are limited to 5 MB and checked for the expected PDF, DOC, or DOCX structure; this is format validation, not malware scanning. Requests are capped at 8 MB to accommodate base64 encoding. Field validation errors omit submitted values.

## Automated acknowledgments

Set SMTP_HOST, SMTP_PORT, SMTP_SECURITY (starttls or ssl), SMTP_FROM, SMTP_USERNAME, SMTP_PASSWORD, and MAIL_MESSAGE_DOMAIN in backend/.env, then restart the backend. plain is available only for a local SMTP test service. Leave SMTP_HOST empty to exercise intake without sending messages.

Each new application inserts one pending acknowledgment in the same transaction. The worker checks every 30 seconds, claims queued work with a recovery lease, sends a plain-text receipt, and marks it sent. SMTP failures retry with exponential delays up to one hour; queued work survives restarts. Duplicate submissions do not enqueue more mail. Failures store exception types rather than applicant data or SMTP responses.

As with any SMTP outbox, a crash after SMTP accepts a message but before the database records success can result in redelivery. Messages reuse a stable Message-ID; SMTP does not guarantee exactly-once delivery. The user-facing success message confirms receipt of the application, not email delivery.

Inspect the applicants and acknowledgments tables with an authorized SQLite client. acknowledgments.state, attempts, next_attempt, and last_error show delivery progress. Do not serve the database or .env as web assets.

## Verify

From backend: .\.venv\Scripts\python.exe -m unittest -v test_applications

Tests use temporary databases and mocked SMTP, including concurrent duplicates, validation, file size/type checks, authorization, delivery failures, and expired leases. They send no email. To check the live WordPress connection, submit a dedicated test email once, repeat for the same role, and verify there is one applicant and one acknowledgment row. Use a local SMTP catcher before enabling real delivery.

References: [CF7 submission hook](https://contactform7.com/2020/07/28/accessing-user-input-data/), [acceptance fields](https://contactform7.com/acceptance-checkbox/), [CF7 additional settings](https://contactform7.com/additional-settings/).
