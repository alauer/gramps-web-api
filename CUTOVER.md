# Cutover notes: production SQLite → SharedPostgreSQL on `perf/combined-v2`

Card t_b3c35883. These are for Jeeves, who runs the cutover; nothing here has been run against production.
Everything was measured in the lab (tachikoma-1, `~/DEV/gramps-lab/`). For the evidence, see
"Regression results" at the end and the card comments.

## 1. The image to run

Build the production image with **gramps-webapi replaced by `perf/combined-v2` @ `82bcf2d`**, and keep
everything else exactly as production has it today. That means the same base digest, the same Gramps 6.0.8,
and the same SharedPostgreSQL addon v0.1.24. Doing it this way means any behaviour change comes from the branch.

```dockerfile
# Dockerfile.combined-v2
FROM ghcr.io/gramps-project/grampsweb@sha256:bf672745c0428ec37f398f51a89e07a0dabe4f2abc1038fd0952e358ae0228a3
# separate source dir: the stock entrypoint runs `python -m gramps_webapi` from
# /app, which would otherwise import the stale 3.26.0 tree in /app/src
COPY . /app/src-v2
RUN pip install --no-cache-dir --no-deps /app/src-v2 \
 && python3 -c "import gramps_webapi; print(gramps_webapi.__file__)"
```

```sh
git -C ~/Code/gramps-web-api fetch origin
git -C ~/Code/gramps-web-api archive --format=tar perf/combined-v2 > ctx.tar   # 82bcf2d
tar -rf ctx.tar Dockerfile.combined-v2
docker build --label branch=perf/combined-v2 --label sha=82bcf2d \
  -f Dockerfile.combined-v2 -t grampsweb:combined-v2-82bcf2d - < ctx.tar
```

The lab image `gramps-lab/combined-v2`, id `sha256:e41e5833…`, was built exactly like this. Its entrypoint
also runs `user migrate` from `/app/src-lab`. Do the same, because the users DB needs the alembic revisions
the branch ships. There are none beyond master, but 3.26.0 → 3.27 adds `e8a2c4f6b1d3`.

**Gotchas**
- The celery worker container must run the **same image**. Tasks open the tree too, and they need the same
  patches: write-path, tree-open, read-cache and batch reads.
- Don't use `--no-deps` with a different base. The branch's dependencies are pinned by the base image.

## 2. Settings for SharedPostgreSQL

The tree directory, mounted at `/root/.gramps/grampsdb/<tree-dir>/`, needs these files:

| file | content |
|---|---|
| `database.txt` | `sharedpostgresql` |
| `name.txt` | the tree's display name; must equal `GRAMPSWEB_TREE` |
| `settings.ini` | see below |
| `meta_data.db` | empty file |

```ini
[database]
dbname='gramps_prod'
host='pg-core'
port='5432'

[tree]
uuid='<new uuid4 hex, one per tree>'
```

Environment (values in `<>` go in the stack's secrets, never in git):

```yaml
GRAMPSWEB_TREE: <tree display name>          # as today
GRAMPSWEB_POSTGRES_USER: <pg role>
GRAMPSWEB_POSTGRES_PASSWORD: <pg password>
GRAMPSWEB_USER_DB_URI: sqlite:////app/users/users.sqlite        # unchanged: keep the users DB as it is
GRAMPSWEB_SEARCH_INDEX_DB_URI: sqlite:////app/indexdir/search.sqlite
GRAMPSWEB_CELERY_CONFIG__broker_url: redis://<redis>/<db>
GRAMPSWEB_CELERY_CONFIG__result_backend: redis://<redis>/<db>
GRAMPSWEB_RATELIMIT_STORAGE_URI: redis://<redis>/<db>
GUNICORN_TIMEOUT: "300"   # see the gotcha on whole-table requests
```

- **The undo history goes into the same PG database.** `create_undo_manager` (`dbloader.py`) builds
  `postgresql+psycopg2://user:pw@host:port/dbname` from `settings.ini` plus the env credentials. The
  `transactions`, `changes` and `connections` tables are created next to the tree tables.
- **The password must be URL-safe.** The undo URL is built by string formatting. `perf/undo-url` fixes
  that, but it is **not** in combined-v2. Use a password of `[A-Za-z0-9_-]` only, and a TCP host. A Unix
  socket path breaks the same URL.
- `REQUEST_READ_CACHE` defaults to `True` on combined-v2. Leave it on. Setting
  `GRAMPSWEB_REQUEST_READ_CACHE=false` turns the per-request read cache off without a rebuild.
- PG role privileges: CONNECT on the DB, and CREATE on schema `public` for the first start, which creates
  the tables. After that, SELECT/INSERT/UPDATE/DELETE on the tables and USAGE on the sequences.

## 3. Moving the data: what the `.gramps` export/import keeps and loses

Procedure:
1. Stop the web and celery containers, so nothing writes.
2. Export: run `GET /api/exporters/gramps/file` as owner, or the Gramps CLI against the SQLite tree:
   `gramps -O <tree> -e tree.gramps -f gramps`.
3. Create the PG tree directory (section 2) and import:
   `gramps -O <tree-dir> -i tree.gramps`.
4. Run `python3 -m gramps_webapi search --tree <tree-dir> index-full`.

| data | kept? | notes |
|---|---|---|
| All 10 object classes, all fields, handles, gramps_ids, `change` times | **kept** | handles are preserved by the XML import, so bookmarks, links and the frontend's cached URLs stay valid |
| Private flags, tags, references, backlinks | kept | `reference` rows are rebuilt on import |
| Bookmarks, researcher, name formats, custom types | kept | stored in the XML header/metadata |
| Name-group mappings (`/name-groups/`) | kept | exported as `<namemaps>` |
| `gender_stats` | **rebuilt** | recomputed from the people on import; stored values may differ from SQLite's if those had drifted. The lab verified PG `gender_stats` equals a recount from `person` |
| **Users DB** (accounts, roles, OIDC links, access tokens, push subscriptions, tree config) | **not in the export** | it is a separate SQLite file (`USER_DB_URI`). Keep the same file/volume. Its tree column refers to the **tree directory id**: if the new tree dir has a different name than the old one, `UPDATE users SET tree='<new-dir>' WHERE tree='<old-dir>'` (single-tree deployments mostly leave it NULL; check first) |
| **Search index** | **not in the export** | rebuild with `search index-full` (lab: 54–124 s for this tree) |
| **Media files** | **not in the export** (`.gramps` holds paths only) | `MEDIA_BASE_DIR` and the media volume stay as they are; paths are relative and unchanged, so files resolve. Use `.gpkg` only if you want the files bundled, which isn't needed here |
| **Undo/transaction history** | **lost** | the SQLite `undo.db` isn't converted. The PG tree starts with an empty history, so `/transactions/history/` is empty and nothing before the cutover can be undone. Keep the old `undo.db` with the SQLite backup if you need it for forensics |
| Thumbnails / request cache | regenerated | caches |

## 4. Verification after import (before opening to users)

Run all of these against both the old (SQLite) and the new (PG) stack. Each must match.

**Object counts**, via the API: `GET /api/metadata/`, then `object_counts`. In SQL on PG:
```sql
SELECT 'people', count(*) FROM person WHERE treeid = :t UNION ALL
SELECT 'families', count(*) FROM family WHERE treeid = :t UNION ALL
SELECT 'events', count(*) FROM event WHERE treeid = :t UNION ALL
SELECT 'places', count(*) FROM place WHERE treeid = :t UNION ALL
SELECT 'citations', count(*) FROM citation WHERE treeid = :t UNION ALL
SELECT 'sources', count(*) FROM source WHERE treeid = :t UNION ALL
SELECT 'repositories', count(*) FROM repository WHERE treeid = :t UNION ALL
SELECT 'media', count(*) FROM media WHERE treeid = :t UNION ALL
SELECT 'notes', count(*) FROM note WHERE treeid = :t UNION ALL
SELECT 'tags', count(*) FROM tag WHERE treeid = :t;
-- :t = SELECT treeid FROM trees WHERE uuid = '<uuid from settings.ini>'
```

**Byte-identical sample.** Compare `sha256` of the response bodies, old vs new, same user:
```
/api/people/?gramps_id=I0511&profile=all&extend=all     (the full benchmark profile)
/api/people/?keys=handle,gramps_id&pagesize=60000&page=1&sort=gramps_id
/api/people/?page=1&pagesize=50&sort=name
/api/families/?keys=handle,gramps_id,father_handle,mother_handle
/api/notes/?keys=handle,gramps_id,text&page=1&pagesize=500&sort=gramps_id
/api/media/?keys=handle,path,checksum&page=1&pagesize=500&sort=gramps_id
/api/metadata/   (everything except database.type/version)
```
plus 30 random `/api/people/<h>?profile=self`. The old stack runs master code, so you're comparing
master on SQLite with combined-v2 on PG. In the lab, master vs combined-v2 on PG was 1403/1403
byte-identical. The only expected SQLite vs PG difference is `database.type`.

**Integrity checks** on PG:
```sql
-- gender_stats equals a recount; 0 rows expected. Note the stored column swap:
-- the "female" column holds the MALE count (core quirk, see metadata_writes.py)
WITH p AS (SELECT replace(split_part(json_data::jsonb #>> '{primary_name,first_name}',' ',1),'?','') k,
                  (json_data::jsonb->>'gender')::int g FROM person WHERE treeid=:t),
r AS (SELECT k, sum((g=1)::int) m, sum((g=0)::int) f, sum((g in (2,3))::int) u FROM p WHERE k<>'' GROUP BY k),
s AS (SELECT given_name k, female m, male f, unknown u FROM gender_stats WHERE treeid=:t)
SELECT count(*) FROM r FULL JOIN s USING (k) WHERE r.k IS NULL OR s.k IS NULL OR (r.m,r.f,r.u)<>(s.m,s.f,s.u);
-- one row per metadata setting
SELECT count(*), count(DISTINCT setting) FROM metadata WHERE treeid=:t;
```

**A smoke write.** As owner, PUT one note with an appended " [cutover]". Check that it appears in
`/api/transactions/history/`, undo it with `POST /api/transactions/history/<id>/undo`, and check the text is back.

## 5. Rollback

Rollback is cheap as long as the SQLite tree is untouched. **Never delete or modify the SQLite tree
directory during the cutover; make a new tree directory for PG.**

1. Stop the web and celery containers on combined-v2.
2. Restore the stack definition from before the cutover: the old image digest and the old tree env.
   The users DB volume was shared, so nothing changes there. If you ran the `UPDATE users SET tree=…`
   from section 3, reverse it.
3. Start the stack. It reads the SQLite tree exactly as it was left.
4. **Writes made on PG after the cutover are not carried back automatically.** If any were made, export
   them from PG (`/api/exporters/gramps/file`) and re-import or re-enter only those changes into SQLite
   with Gramps desktop's import-merge, or take them from `/api/transactions/history/?old=true&new=true`.
   Keep the cutover window short, and record the last PG transaction id before you roll back.
5. Rebuild the search index on SQLite only if it was rebuilt in place. It isn't, if you used a separate
   indexdir per stack, which is recommended.

## 6. Known limitations (none caused by combined-v2; all identical on master)

- **Whole-table requests are slow on every backend, and the API ignores `pagesize` without `page`.**
  `GET /api/people/?pagesize=20&profile=all` (no `page`) returns the whole table: 18.6 min on lab PG,
  on both branches. The frontend always sends `page`, so this hits API clients like Genie. Card
  t_a2657860 has the fuller investigation. Raise `GUNICORN_TIMEOUT` with care: a long request occupies
  a worker.
- `/api/types/custom/*` lists come from Gramps `set`s, so their order changes with each process's hash
  seed, i.e. on every container restart. That's true on master too. Set `PYTHONHASHSEED=0` in the stack
  for a stable order across restarts and stacks; this is optional.
- After any write, master rewrites the stored order of set-valued metadata (e.g. `event_names`).
  combined-v2 only writes changed settings. The content is the same.
- `gender_stats` and name groups aren't restored by undo, and neither is the researcher. That's core
  behaviour, the same on master.
- The `perf/undo-url` fix (password escaping, Unix socket) isn't included. See section 2.
- **Check & repair (`POST /api/trees/-/repair`, the admin UI's "Repair tree") takes ~32–35 min on this
  tree, and runs as one PG transaction.** It's safe on combined-v2, and it behaves exactly as on master
  (section 9). But with `GUNICORN_TIMEOUT: "300"` and *no* celery, gunicorn kills the worker after 5 min.
  The repair then rolls back completely: no data changes, the UI shows a 500 error, and the write lock is
  released. **Run celery in production** (section 2 already sets it). The task then runs in the worker
  with no HTTP timeout, and the UI polls `/api/tasks/<id>`. Don't raise `GUNICORN_TIMEOUT` to 3600 just
  for this.

## 7. Regression results (lab, master 7af6fc6 vs combined-v2 82bcf2d, both on PG)

See the card comments for the tables. In short:
- **GET sweep:** 1403 requests across 86 route × method combinations, **1403 byte-identical**: status,
  body, X-Total-Count, ETag and Content-Type.
- **Writes and undo:** 227 lockstep steps covering POST/PUT/DELETE on every class, `/objects/`,
  edit-by-handle, delete-by-handle, every merge endpoint, `/transactions/`, and undo of every
  transaction. 223 steps were identical. 4 differ, all from a single harness artefact (JSON POSTed to the
  file-upload endpoint makes the server mint random handles). Every object table was restored on both sides.
- **pytest:** combined-v2 with PG 3546 passed / 0 failed; combined-v2 on SQLite 3507 passed / 23
  skipped (PG-only) / 0 failed.
- **Rebase onto upstream master:** 0 conflicts. Upstream hasn't moved since 7af6fc6 (v3.27.0).
- **Exports (same restored dump on both sides, `reg/regexport*.py`):** 11 format × option pairs, every
  one **identical**:
  - `.gramps` default/public/nolivingnames: raw byte-identical, 247/241/245 MB.
  - CSV and vCard: raw byte-identical.
  - GEDCOM 5.5.1 and GEDCOM 7 (default/public/nolivingnames): identical once the HEAD record's own
    volatile lines are masked. Those are `1 DATE`, `2 TIME` and, for 5.5.1 only, `1 FILE <export dir>/<uuid4>.ged`
    (the server's random temp file name). Nothing outside HEAD is masked.
  - `POST /exporters/gramps/file` then `GET …/processed/<file>`: identical.
- **Importers and `/objects/delete/` (`reg/regwrite2.py`):** both sides imported Gramps' bundled
  `data.gramps` and `sample.ged`, deleted all repositories, then undid all three.
  - Status codes, row counts and every table were **identical with handles masked**.
  - Exact bytes differ only because the importers mint random handles (`importxml` sets `replace_import_handle`
    on a non-empty tree; GEDCOM always does).
  - **Gotcha, on master too:** undo does not remove imported objects. The import transactions are recorded with
    no change rows, so 102 people etc. stay after "undo". Import into an empty PG tree once, and don't
    count on undo for it.
- **Remaining routes (`reg/regrest.py`, pristine data):** 82/82 steps identical.
  - `POST /<type>/query/` for all 10 types: select, where, order, count and `after` cursor.
  - Custom filters: POST, PUT, use, DELETE.
  - `PUT /media/<h>/file`, DELETE on people/events/places/sources, name-group 400s, `/`, swagger.
  - Then undo; every object table was restored on both sides.
- **Media files (`reg/regmedia.py`):** 68/68 identical, on synthetic files at the stored paths of
  8 real records (file, download, thumbnails, crops, tiles, face detection, media ZIP archive members).
- **Endpoint × method matrix:** `regression/endpoint-matrix.md`. It covers all 228 route × method entries
  (the same set on both branches), with a reason for every "differs" and every "not run".

## 8. Concurrency run (lab, combined-v2 on PG, `reg/regconc.py`)

The run used 8 writers shaped like Genie (14.8 % POST /notes, 85.2 % GET + PUT /media note_list) and 8 readers (profile, I0511 full profile, people page sort=name, families page, metadata, media). It ran for **600 s** against 4 gunicorn workers.

| metric | value |
|---|---|
| HTTP errors | **0** (3733 POST 201, 2415 PUT 200, 21285 GET media 200, 19343 reads 200) |
| write throughput | **614 writes/min** |
| read throughput | 1933 reads/min |
| PUT media p50 / p95 | 220 / 397 ms |
| POST note p50 / p95 | 171 / 349 ms |
| reads (all) p50 / p95 | 184 / 730 ms |
| notes lost / phantom | **0 / 0** (3733 posted, all 3733 in PG) |
| attachments lost / duplicate | **0 / 0** (2415 PUTs over 300 media) |
| undo-log transactions | 6148, which is exactly the 6148 successful writes |
| metadata rows / distinct settings | 39 / 39 |
| gender_stats vs recount from `person` | 6 rows differed before and after the run (no change from the load). **Explained:** the run started from `reg_v2` *after* the write+undo test, and undoing a person add does not uncount `gender_stats` (core Gramps, identical on master). That left the harness's own test names behind. On a freshly restored dump the recount gives **0 rows**. Not caused by the patches, and not drift in the real tree. |

## 9. Check & repair (`POST /api/trees/-/repair`), lab, card t_e8f40338

The two sides ran **one at a time** on a freshly restored dump (`reg/regrepair.py`, 2 h client timeout,
in-request, `GUNICORN_TIMEOUT=3600`). PG activity was sampled every 5 s.

| | master 7af6fc6 | combined-v2 82bcf2d |
|---|---|---|
| status / body | 201 `{"message":"","num_errors":0}` | 201 `{"message":"","num_errors":0}` |
| duration | 2069.5 s | 1919.2 s |
| undo log | 1 txn, `Check Integrity`, first/last NULL, 0 change rows | the same |
| object + side tables | unchanged, and A==B (all 14 tables, incl. `reference`, `gender_stats`, metadata) | unchanged |
| task_tree row | `succeeded`, lock released | `succeeded`, lock released |
| PG backends | 1, a single transaction of 2067 s | 1, a single transaction of 1919 s |

**The earlier "master wrote a txn, v2 none" was a harness artefact.** `regtail.py` calls A, then B. The
client timed out on A after 1800 s, and the exception ended the run, so **B was never called**. v2's
users DB has no `check_repair_database` row from that run. Master's call kept running server-side and
committed its txn at 1979 s.

**Why the empty txn (both sides, core behaviour):** `check_database` wraps everything in
`DbTxn("Check Integrity", batch=True)`. Batch txns don't record change rows, so the undo DB always
logs one row with no changes. It can be undone, and undoing it is a no-op. That makes it
indistinguishable from a no-op repair in `/transactions/history/`.

**Where the time goes** (both sides, from the samples): about 7 min reading all 370k citations, about
2 min reading events, about 15–16 min in `check_*_references`/`check_backlinks` (one prepared by-handle
lookup per object), about 2 min in tag/media passes, and about **2.7 min rebuilding the whole
`reference` table**. The rebuild is unconditional on SharedPostgreSQL: the addon's `transaction_commit`
calls `reindex_reference_map()` for every batch txn. pg_stat shows 1,541,338 rows deleted and
re-inserted on both sides, and the content stays identical. Even a clean tree pays for it.

**Where combined-v2's write path differs, and why it doesn't matter here:** `metadata_writes`
replaces `_set_all_metadata` on close. Master rewrote all 38 metadata settings and the whole
`gender_stats` table (5,566 rows deleted and re-inserted). v2 wrote 1 setting and no `gender_stats`
rows. The stored content is identical either way (semantic metadata digest and `gender_stats` md5 A==B).
The undo DB's shared engine changes how connections are pooled, but not what is written: it is the same
single `transactions` row.

**Killed mid-run (v2, 240 s in, the state any `GUNICORN_TIMEOUT` < ~35 min produces):**

| signal | client sees | tables | undo log | PG | task lock |
|---|---|---|---|---|---|
| SIGABRT (gunicorn timeout) | 500 | unchanged | nothing | backend gone, rolled back | row `failed`, lock released at once |
| SIGKILL (OOM, restart) | connection reset | unchanged | nothing | backend gone, rolled back | row stays `running` with the write lock until reaped (`TASK_HEARTBEAT_TIMEOUT` 300 s, then `lost`); meanwhile another repair gets 409 `task_locked`, but normal edits still work |

**Verdict: safe on combined-v2/PG.** The behaviour matches master's, the repair is atomic, and an
interrupted repair leaves no partial state. The caveats are operational, not correctness issues; see
section 6.
