#!/usr/bin/env bash
# No set -e — each step handles its own failure so the app server always starts.

echo "Starting Lendpoint..."

until nc -z redis 6379; do
  sleep 1
done
echo "Redis ready"

until nc -z db 5432; do
  sleep 1
done
echo "Database ready"

# Only the dedicated one-shot `migrate` service (docker-compose.yml) runs
# migrations/collectstatic. web/websocket/celery*/celery-beat all build from
# this same image and used to each run this block on every startup — since
# none of them depend on each other, they raced against each other applying
# the same migrations concurrently, occasionally throwing "relation already
# exists" / duplicate-key errors. Those containers now wait on `migrate`
# completing successfully (service_completed_successfully) and skip this
# block entirely.
if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    echo "Running shared migrations..."
    if python manage.py migrate_schemas --shared; then
        echo "Shared migrations complete"
    else
        echo "WARNING: Shared migrations failed — proceeding anyway (check logs)"
    fi

    echo "Running tenant migrations (safe mode — skips missing/broken schemas)..."
    if python manage.py migrate_tenants_safe --skip-shared; then
        echo "Tenant migrations complete"
    else
        echo "WARNING: Tenant migrations failed — proceeding anyway (check logs)"
    fi

    # Plan rows (names, prices, features) come from code — seed_plans.py is
    # idempotent and also renames/retires old plans, so every deploy ships
    # the current Starter / Professional / Enterprise line-up.
    echo "Syncing subscription plans..."
    if python manage.py seed_plans; then
        echo "Subscription plans synced"
    else
        echo "WARNING: seed_plans failed — plans may be out of date (check logs)"
    fi

    echo "Collecting static files..."
    if python manage.py collectstatic --noinput; then
        echo "Static files collected"
    else
        echo "WARNING: collectstatic failed (possible stale root-owned files in static volume) — static files may be stale, app will start"
    fi
else
    echo "Skipping migrations/collectstatic (handled by the dedicated migrate service)"
fi

echo "Starting application"
exec "$@"