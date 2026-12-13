#!/bin/bash
set -e

echo "🚀 Starting process: $@"
echo "📝 DJANGO_SETTINGS_MODULE: ${DJANGO_SETTINGS_MODULE}"
echo "🔍 DEBUG mode: $(python -c 'from django.conf import settings; print(settings.DEBUG)')"

exec "$@"