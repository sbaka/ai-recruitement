# Recruitment backend

See [WordPress setup](../wordpress/README.md) for installation, API configuration, form mapping, and acknowledgments.

Run tests: `.\.venv\Scripts\python.exe -m unittest -v test_applications`.

The existing React frontend remains browser-only; the authenticated submission API is intended for the WordPress bridge. Do not put WORDPRESS_API_KEY in frontend environment variables.
