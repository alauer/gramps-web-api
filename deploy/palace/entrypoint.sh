#!/bin/sh
# Same as the upstream docker-entrypoint.sh, except user-DB migrations run from the fork's
# source (/app/src-palace). The base image's /app/src is the old upstream tree; migrating from
# there would never apply this branch's alembic revisions.
set -e
if [ -z "$GRAMPSWEB_SECRET_KEY" ]; then
    if [ ! -s /app/secret/secret ]; then
        mkdir -p /app/secret
        python3 -c "import secrets;print(secrets.token_urlsafe(32))" | tr -d "\n" > /app/secret/secret
    fi
    export GRAMPSWEB_SECRET_KEY=$(cat /app/secret/secret)
fi
cd /app/src-palace/
python3 -m gramps_webapi --config /app/config/config.cfg user migrate
cd /app/
exec "$@"
