# Gramps Web (Palace): build, deploy, upgrade, rollback

This is the operator runbook for the family Gramps Web, which runs this fork of `gramps-web-api`.
A person who has never seen the setup should be able to deploy, upgrade or roll back with it
alone. If a step here doesn't match reality, fix this file in the same PR as the change.

| What | Where |
|---|---|
| Source | `alauer/gramps-web-api`, deploy branch **`palace/main`** (protected: PR + green checks) |
| Image | `ghcr.io/alauer/gramps-web-api` (public). Built only by `.github/workflows/palace-image.yml` |
| Image recipe | `deploy/palace/Dockerfile`, `deploy/palace/entrypoint.sh` |
| Stack definition | `deploy/palace/compose.yml`, the Portainer stack **`gramps-web`** (id 88) on oberon |
| Stack variables | `deploy/palace/stack.env.example` (names, plus where each secret lives) |
| Secrets | 1Password vault **Jeeves**: `pg-core gramps_tree (Gramps Web tree DB)`, `pg-core gramps_search (Gramps Web search index)` |
| Data | `/volume1/docker/gramps/` on oberon. The tree is in PostgreSQL `pg-core` / `gramps_tree`; search is in `gramps_search` |

## 1. How an image gets built (nobody builds prod images by hand)

1. Open a PR against `palace/main`. The workflow runs:
   - `unit tests` (typecheck, plus pytest on Python 3.11 and 3.15);
   - an image **build** (not pushed), plus a smoke test.
2. Merge when everything is green.
3. On the push to `palace/main`, the workflow re-runs the tests and builds `deploy/palace/Dockerfile`. Then it:
   - smoke-tests the image: the version must match `gramps_webapi/_version.py`, and the user-DB migrations must run;
   - **pushes** `ghcr.io/alauer/gramps-web-api` with these tags:
     - `sha-<full commit>` (immutable);
     - `palace` (moving);
     - `palace-v*` for git tags;
   - attaches an SBOM and a signed build-provenance attestation.
4. The run's **Summary** shows the digest to deploy (`sha256:…`).

**The image recipe:** the exact upstream Gramps Web image that production ran before the fork, pinned by digest (`BASE_IMAGE` in the Dockerfile). It holds the frontend, Gramps core, the SharedPostgreSQL addon and every dependency. Only the Web API Python package is replaced by this repo's source, installed with `--no-deps`, so nothing else moves.

The custom entrypoint runs the user-DB migrations from the fork's source (`/app/src-palace`). The base image's `/app/src` is the older upstream code and wouldn't apply our migrations.

**Moving the base image** (an upstream Gramps Web release) is a deliberate PR that changes `BASE_IMAGE`. Treat it like any upgrade (§3), including the rehearsal.

Verify an image before deploying it:
```sh
docker buildx imagetools inspect ghcr.io/alauer/gramps-web-api:sha-<commit>        # digest + platforms
gh attestation verify oci://ghcr.io/alauer/gramps-web-api@sha256:<digest> -R alauer/gramps-web-api
```

## 2. Deploy / redeploy (Portainer)

1. Portainer, then oberon, then **Stacks**, then **gramps-web**, then **Editor**.
2. The editor content must be **exactly** `deploy/palace/compose.yml` from `palace/main`. Paste it if it differs.
3. Under **Environment variables**, every name in `stack.env.example` must be set:
   - set `GRAMPSWEB_IMAGE_DIGEST` to the digest from the workflow summary;
   - the secrets come from 1Password.

   The stack refuses to start if a required variable is missing; that's the `:?` in the compose file.
4. **Update the stack**, with "Re-pull image" **on**. The digest pin makes the pull exact.
5. Verify, all of these:
   - `https://<domain>/api/metadata/` returns **401** without a login. That means it's serving.
   - Log in in the browser. Open a person and a media item.
   - The container image is the pinned digest:
     ```sh
     docker inspect grampsweb grampsweb_celery --format '{{.Name}} {{.Image}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
     ```
   - The celery log shows `ready.`.

   The web and celery containers must run the **same** image, which the compose file guarantees.

Expect about 30 s of downtime for the container swap. User-DB migrations run on start (`alembic`, see the web container log).

## 3. Upgrade checklist (any change to code, base image or stack)

- [ ] The PR is green: unit tests, palace image build and smoke.
- [ ] Data model changes (Gramps schema, SharedPostgreSQL addon, users-DB alembic) were rehearsed in a lab against a copy of prod. See `CUTOVER.md` and the migration rehearsal scripts.
- [ ] The prod backup is current: Hyper Backup of `/volume1/docker/gramps`, plus `pg_dump -Fc` of `gramps_tree` and `gramps_search` (§5).
- [ ] The current digest is written down. That's your rollback target.
- [ ] The family has been told. Genie/Bea's automated writes are paused for the window.
- [ ] Deploy (§2), verify (§2.5), then let writers back in.

## 4. Rollback

**To the previous image**, when the code is bad but the data is fine:
1. In the Portainer stack variables, set `GRAMPSWEB_IMAGE_DIGEST` back to the previous digest.
2. Update the stack. That's all; the database is untouched.

**If the bad release ran a users-DB migration**, the old code may not start, or may misbehave, against the newer users-DB schema. Two fixes:
- restore `users/users.sqlite` from the backup taken before the deploy; or
- run the matching alembic downgrade.

Then roll back the image.

**To the pre-fork SQLite setup**, the 2026-12-13 cutover point (last resort): see `/volume1/docker/gramps/backups/20261213-1700-cutover/` (`SHA256SUMS`, `config/stack88.rollback.yml`). Writes made on PostgreSQL after the cutover don't carry back.

## 5. Backups (PostgreSQL)

```sh
# inside the pg-core container (Portainer -> pg-core -> Console), as postgres:
pg_dump -U postgres -Fc -f /var/lib/postgresql/backups/gramps_tree-$(date +%F).dump   gramps_tree
pg_dump -U postgres -Fc -f /var/lib/postgresql/backups/gramps_search-$(date +%F).dump gramps_search
```
- The search index can always be rebuilt instead of restored:
  ```sh
  python3 -m gramps_webapi --config /app/config/config.cfg search --tree <tree-dir-id> index-full
  ```
  Run it in the web container after `export GRAMPSWEB_SECRET_KEY=$(cat /app/secret/secret)`. It takes about 10 minutes on the NAS.
- The tree directory (`pgtree/<id>/settings.ini`) names the database and the tree uuid. Back it up with the data dir.

## 6. Known gotchas

- `docker exec`/console sessions don't get the entrypoint's `GRAMPSWEB_SECRET_KEY`. Export it from `/app/secret/secret` before running any `python3 -m gramps_webapi …` command.
- Undo via the API returns **202** (it runs asynchronously in celery), not 200.
- Clients must send `page` with `pagesize`. Without it, the API returns the whole table, which can take minutes.
- Never let Watchtower update this stack (it's labelled off). Updates go through §1–§2 only.
