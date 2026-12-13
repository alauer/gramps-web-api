# Palace production image for Gramps Web API (fork alauer/gramps-web-api).
#
# Built by .github/workflows/palace-image.yml and pushed to ghcr.io/alauer/gramps-web-api.
# Never build this by hand for production: the workflow is the only path to the registry,
# and it runs the full test suite + typecheck first.
#
# Shape: the EXACT upstream Gramps Web image that production ran before the fork
# (frontend, Gramps core 6.0.8, SharedPostgreSQL addon, all Python deps), with only the
# Web API package replaced by this branch's source. Pinned by digest so a rebuild of the
# same commit is the same image.
ARG BASE_IMAGE=ghcr.io/gramps-project/grampsweb@sha256:bf672745c0428ec37f398f51a89e07a0dabe4f2abc1038fd0952e358ae0228a3
FROM ${BASE_IMAGE}

ARG EXPECTED_VERSION=""
ARG GIT_SHA=unknown
ARG BUILD_DATE=unknown

# Separate source dir: the base entrypoint and /app/src carry the OLD (3.26) source.
# Installing over site-packages with --no-deps keeps every base dependency byte-identical.
COPY . /app/src-palace
RUN pip install --no-cache-dir --no-deps /app/src-palace \
 && cd / \
 && python3 -c "import gramps_webapi._version as v, sys; e='${EXPECTED_VERSION}'; print('gramps_webapi', v.__version__); sys.exit(1 if e and v.__version__ != e else 0)" \
 && python3 -c "import gramps_webapi, sys; p=gramps_webapi.__file__; print(p); sys.exit(0 if '/site-packages/' in p else 1)"

COPY deploy/palace/entrypoint.sh /palace-entrypoint.sh
ENTRYPOINT ["/bin/sh", "/palace-entrypoint.sh"]
# Setting ENTRYPOINT resets the inherited CMD to null: restate the base image's CMD exactly.
CMD ["/bin/sh", "-c", "exec gunicorn -w ${GUNICORN_NUM_WORKERS:-8} -b 0.0.0.0:5000 gramps_webapi.wsgi:app --timeout ${GUNICORN_TIMEOUT:-120} --limit-request-line 8190 --preload"]

LABEL org.opencontainers.image.source="https://github.com/alauer/gramps-web-api" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.title="gramps-web-api (Palace)" \
      org.opencontainers.image.description="Gramps Web with the alauer/gramps-web-api fork (PostgreSQL performance work)" \
      org.opencontainers.image.base.name="ghcr.io/gramps-project/grampsweb"
