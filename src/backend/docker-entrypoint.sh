#!/bin/sh
set -e
cd /app
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    alembic upgrade head
fi
exec "$@"
