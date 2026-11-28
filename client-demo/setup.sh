#!/bin/sh
set -eu
cd /var/www/html
attempt=0
until [ -f wp-config.php ] && wp db check --quiet >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 60 ]; then echo "WordPress database did not become ready." >&2; exit 1; fi
  sleep 2
done
if ! wp core is-installed; then
  wp core install --url=http://localhost:8080 --title="Demo client careers" --admin_user="$DEMO_ADMIN_USER" --admin_password="$DEMO_ADMIN_PASSWORD" --admin_email=demo@example.test --skip-email
fi
if ! wp plugin is-installed contact-form-7; then wp plugin install contact-form-7; fi
wp plugin activate contact-form-7 client-demo northstar-applications
wp eval-file /demo/seed.php
# Point the Northstar bridge at the backend. Without a usable key the bridge stays inactive
# (it does nothing until NORTHSTAR_CF7_FORM_ID is defined), so the form still saves locally.
if [ "${#NORTHSTAR_API_KEY}" -ge 32 ]; then
  wp config set NORTHSTAR_API_URL "$NORTHSTAR_API_URL" >/dev/null
  wp config set NORTHSTAR_API_KEY "$NORTHSTAR_API_KEY" >/dev/null
  wp config set NORTHSTAR_ALLOW_HTTP true --raw >/dev/null
  wp config set NORTHSTAR_CF7_FORM_ID "$(wp option get northstar_demo_form_id)" --raw >/dev/null
  printf '
Backend connected: submissions are forwarded to %s
' "$NORTHSTAR_API_URL"
else
  printf '
WARNING: WORDPRESS_API_KEY is missing or shorter than 32 characters, so the backend is NOT connected.
Start with: docker compose --env-file backend/.env -f client-demo/compose.yaml up -d
' >&2
fi
printf '\nClient form: http://localhost:8080/\nSaved applications: http://localhost:8080/wp-admin/admin.php?page=client-demo-inbox\n'
