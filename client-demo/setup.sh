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
wp plugin activate contact-form-7 client-demo
wp eval-file /demo/seed.php
printf '\nClient form: http://localhost:8080/\nSaved applications: http://localhost:8080/wp-admin/admin.php?page=client-demo-inbox\n'
