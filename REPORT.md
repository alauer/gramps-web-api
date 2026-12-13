# Gramps Web API on SharedPostgreSQL: query and interface optimizations

Lab study, 2026-12-11. All numbers come from the DEV lab (tachikoma-1). The
tree has 53,658 people, 184k events and 371k citations. The image is the
production grampsweb image (Gramps 6.0.8, SharedPostgreSQL addon), with
gramps-webapi replaced by the branch under test. Postgres is paradedb pg17
on the same host. "master" means upstream master `7af6fc6`, built the same
way, so prototype numbers compare like for like. `I0511` is an anonymous
benchmark handle.

## TL;DR

The PostgreSQL penalty is **not** slow SQL. Server time per request is
1-11 ms. The penalty comes from **round trips**: Gramps Web API reopens the
tree on every request, and Gramps' desktop-oriented open, close and
one-object-per-query reads cost hundreds or thousands of statements per
request. Three prototypes remove most of that. A fourth (raw-name-sort)
fixes the one slow list view, which is Python-bound on both backends:

| measurement (median) | A: SQLite 3.26 | B: PG 3.26 | PG master | PG write-path | PG tree-open¹ | PG read-cache | PG combined² |
|---|---|---|---|---|---|---|---|
| person profile (30 random) | 11.4 | 27.0 | 26.2 | 26.0 | **10.4** | 25.3 | **10.2** ms |
| I0511 full profile (`profile=all&extend=all`) | 36.1 | 90.6 | 90.6 | 93.0 | 73.9 | 59.0 | **43.7** ms |
| people page 50, `sort=name` | 3501 | 3502 | 3521 | 3620 | 3493 | 3512 | 3538 ms |
| families page 50 | 40.3 | 40.8 | 40.6 | 40.5 | **24.3** | 40.2 | **24.6** ms |
| all 53k people, handles only | 3654 | 3789 | 3799 | 3943 | 3896 | 3726 | 3781 ms |
| filter: I0511's ancestors | 224 | 506 | 464 | 485 | 481 | **315** | **312** ms |
| filter: one surname (HasNameOf, full scan) | 2372³ | 6041³ | 6169³ | 6127³ | — | — | 6285 ms |
| **note write p50 (4 readers running)** | **48** | 541 | 536 | **66** | — | — | **28** ms |
| note write p95 | 53 | 556 | 559 | **88** | — | — | **51** ms |

¹ `perf/tree-open` is stacked on `perf/write-path`. ² `perf/combined` is
tree-open plus read-cache. ³ From the earlier runs (`base-1505`,
`write-path`). The 7-way run lost its token after 15 minutes, a bench bug
that is now fixed. `final2` re-runs A / master / write-path / combined; see
*Final bench* below.

**`perf/raw-name-sort`** (separate run, `results/sortbench.txt`): people page
50, `sort=name`: A 3559 / PG master 3445 / **PG raw-name-sort 650 ms**. That
is 5.3x faster than master and 5.5x faster than SQLite today. Finding 4
covers its one regression (a single 53k-row page).

Headline results: **writes are 19x faster (542 → 28 ms combined; 64 ms with
write-path alone), now faster than SQLite's 46 ms. A single-person profile
is 2.6x faster (26 → 10 ms), also faster than SQLite. The full I0511
profile is 2.2x faster (96 → 43 ms).** Parity holds: object counts and the
full I0511 profile JSON are byte-identical between master and every
prototype.

## Method

- `tools/bench2.py` runs `bench.py`'s nine measurements unchanged (same
  URLs, seed-42 sample, repetitions and medians) against any number of
  ports. It deletes the notes it creates, and `parity` compares the whole
  I0511 profile, not just three keys.
- `tools/sqlcount.py` resets `pg_stat_statements`, fires one request, and
  reports statement counts and server time per statement.
- `tools/openclose.py` and `tools/reqprof.py` run cProfile on the tree's
  open/close or on one request, in-process inside the container.
- `tools/fetchcount.py` counts raw object reads per request, total and
  distinct.
- `tools/sortparity.py` compares the full 53k-person order of `sort=name`,
  `-name` and `name,-change` across ports. `tools/sortbench.py` and
  `tools/bigpage.py` time sorted pages of 50 to 53k rows.
- `tools/testrun.sh` runs upstream's pytest suite inside the lab image
  against a throwaway `postgres:17` (as upstream's `test-base-image` CI
  job does). See finding 7: the PostgreSQL tests only run with a lab fix.
- Each prototype runs as its own compose service (`gw-<branch>` on
  127.0.0.1:511x) with a copy of gramps-b's tree dir, against the same
  lab-pg tree.

## Findings, ranked by impact ÷ effort

### 1. Every write rewrites the whole gender_stats table (write-path) — impact: very high, effort: small

**Root cause.** `DbGeneric.close()` (`gramps/gen/db/generic.py:850-861`)
calls `_set_all_metadata()` (`generic.py:876-928`). That writes all 38
settings, each with its own SELECT + UPDATE + BEGIN + COMMIT
(`shareddbapi.py:475-500`). After any commit it also calls
`save_gender_stats()` (`generic.py:916`, `shareddbapi.py:1253-1266`): one
`DELETE … WHERE treeid` followed by one INSERT per given name. Gramps Web
API opens and closes the tree for **every** write request
(`gramps_webapi/app.py:392` teardown → `api/util.py` `close_db`).

**Evidence** (`sqlcount.py`, `POST /api/notes/`, master):
```
5566 | 36.75 ms | INSERT INTO gender_stats (treeid, given_name, female, male, unknown) …
  39 |  0.30 ms | SELECT json_data FROM metadata WHERE setting = $1 AND treeid = $2
  38 |  0.61 ms | UPDATE metadata SET json_data = $1 WHERE setting = $2 AND treeid = $3
  38 |  0.29 ms | SELECT $1 FROM metadata WHERE setting = $2 AND treeid = $3
TOTAL 5807 statements, 49.2 ms server time, 491 ms wall
```
A note cannot change gender statistics. About 440 ms of the 491 ms is
round trips.

**Fix (prototype `perf/write-path`).** `future_gramps/metadata_writes.py`
patches `DbGeneric.load` to remember the serialized settings and a copy of
the gender statistics. It also patches `_set_all_metadata` to write only
the settings whose serialized value changed and only the given names whose
counts changed, in one transaction. When more than 25% of names changed
(after an import or the "rebuild gender statistics" tool), it falls back
to Gramps' full rewrite.

**Measured.** 5,807 → **90** statements per note POST, server time
49 → 9.7 ms. Write p50 under 4 readers: **536 → 66 ms**, p95 559 → 88 ms.
Reads unchanged.

**Risk: low.** The table has no unique key, so the delta is
DELETE-by-name followed by INSERT. Gramps' `save_gender_stats` writes the
male count into the column named `female` and reads it back from there.
The patch keeps that (consistent) mislabelling, and a test guards it. As a
bonus, concurrent workers no longer overwrite each other's settings and
gender counts with stale copies. One upstream test
(`test_close_db.py::test_real_tree_is_writable_after_close_fails`) relied
on close() always writing, so it now changes a setting first.

**SQLite:** yes. The same 5.6k-statement rewrite happens there, only it's
cheaper per statement. **Owner: core** (`DbGeneric._set_all_metadata`,
`DBAPI`/`SharedDBAPI.save_gender_stats`). Prototyped as a `future_gramps`
patch, upstream's own mechanism for core fixes that land early.

### 2. Opening a tree costs ~24 ms and ~45 statements per request (tree-open) — impact: high, effort: medium

**Root cause.** `DbGeneric.load()` (`generic.py:706-836`) is built for a
desktop that opens a tree once. Per open on PG (`openclose.py`, cProfile,
n=30): `get_surname_list` 5.9 ms (`SELECT DISTINCT surname … ORDER BY`,
`shareddbapi.py:1314`), 39 × `_get_metadata` 4.6 ms (one query each,
`shareddbapi.py:453`), connect 4.2 ms, `use_json_data` and `_schema_exists`
4.6 ms (`information_schema.columns/tables`, `sharedpostgresql.py:334-356`,
a slow catalog view), and `get_gender_stats` 4.6 ms (5,566 rows,
`shareddbapi.py:1239`). On writes, the undo DB also builds a new
SQLAlchemy engine for every request (`gramps_webapi/undodb.py:324`, and
`close()` disposes it): a second connection plus `create_all`'s catalog
probes, ~17 ms.

**Fix (prototype `perf/tree-open`, stacked on write-path).**
`future_gramps/fast_load.py`, active only while `load()` runs (not for
`force_schema_upgrade`):
- `surname_list` and `genderStats` become lazy properties, read on first
  use. Only person writes and some desktop tools use them; `/metadata`
  surnames still work.
- All settings are read with **one** `SELECT setting, json_data FROM
  metadata WHERE treeid = ?`.
- On PostgreSQL backends only, positive answers to `table_exists` and
  `column_exists` are remembered per process, keyed by tree dir and
  `settings.ini` mtime.
- `undodb.py`: one SQLAlchemy engine per (process, URL) for server
  databases. `create_all` runs once per process, and `close()` no longer
  disposes the shared pool. Not applied to SQLite.

**Measured.** Readonly open+close **23.8 → 8.7 ms**, write open+close
**55 → 10 ms**. A trivial GET runs 7 statements, down from ~45. Person
profile **26.2 → 10.4 ms**, families page 40.6 → 24.3 ms.

**Risk: medium.** It is a monkey-patch of `load()` internals, guarded by
8 tests. Lazy gender stats stay consistent with write-path, which skips
the diff when they were never read. The schema cache only remembers
"exists", so a new tree still gets its schema created. The shared engine
is keyed by PID so `gunicorn --preload` forks don't share sockets.

**SQLite: yes** for the surname list and gender stats (8.7 ms of SQLite's
per-request open was almost all those two). **Owner:** core for lazy
loading and the metadata batch (`DbGeneric.load`); addon for the schema
probes (`SharedPostgreSQL.Connection`); webapi for the undo engine.

### 3. N+1 object reads, mostly repeats (read-cache) — impact: high on profile/filter endpoints, effort: small

**Root cause.** Every `get_*_from_handle`/`get_raw_*_data` is one query
(`shareddbapi.py:1217`, a prepared statement). The profile and extend
code (`api/resources/util.py`) reads the same events, places, citations
and people over and over.

**Evidence** (`fetchcount.py`, I0511 `profile=all&extend=all`):
```
event     reads 285 distinct 61
citation  reads 113 distinct 60
place     reads 100 distinct 18
person    reads  95 distinct  9
family    reads  28 distinct  4
TOTAL     reads 625 distinct 156
```
pg_stat_statements: 726 statements, 11.2 ms server time, 91 ms wall.

**Fix (prototype `perf/read-cache`).** `api/read_cache.py` is installed by
`get_db_handle()` on the request's **read-only** handle only (not Celery
tasks, not `get_db_outside_request` callers). It keeps each object's JSON
and re-parses it on every hit, because Gramps stashes the mutable object
in the raw dict (`_object`) and callers may change it. A missing object is
remembered as missing. Capped at 10k objects. The cache is switched off
and emptied once the request opens a write handle. Config
`REQUEST_READ_CACHE` (default on).

**Measured.** I0511 full profile 726 → **257** statements, **90.6 → 59.0
ms** (alone) and **43.7 ms** combined with tree-open. Ancestors filter
**464 → 315 ms**.

**Risk: low.** Request-scoped, read-only, and copy-on-read. **SQLite:**
small gain (reads there are in-process). **Owner: webapi.** The next step
is batching the 54 remaining `find_backlink_handles` and the per-event
reads with the existing `_get_raw_data_many` backport.

### 4. `sort=name` deserializes all 53k people (both backends) (raw-name-sort) — impact: high for list views, effort: small

**Root cause.** `get_raw_sort_key_functions` (`api/resources/sort.py:315`)
only knows `gramps_id`, `change` and `private`. `sort=name`, the people
list's name column, therefore falls through to `sort_objects`, which builds
every Person object (`base.py:706`). cProfile of one request: 7.8 s total,
of which `json_utils.data_to_object` takes 4.3 s (5.7M calls) and
`_iter_raw_data` takes 2.2 s. The cost is Python, so SQLite pays it too.

**Fix (prototype `perf/raw-name-sort`).** A raw `name` key for Person
(`sort.py`), computed by a new `name_format.raw_sorted_name()`. That calls
the **same generated Gramps format function** that
`NameDisplay.sorted_name` ends up in, and passes it the raw surname dicts
that Gramps would otherwise build from `Surname` objects. The format is
resolved like `_is_format_valid` (an inactive or unknown `sort_as` falls
back to the default format), and it uses the same per-locale/tree
displayer as `Sort.by_person_sorted_name_key`. Gramps' own
`NameDisplay.raw_sorted_name` (`gramps/gen/display/name.py:995`) is **not**
usable: its built-in raw functions disagree with the object path. Measured
in the lab image (`tools/rawname_check.py`), an empty given name gives
`'Smith'` via `sorted_name` and `'Smith,'` via `raw_sorted_name`, so the
order would change. That is a small core bug worth reporting.

**Measured** (`results/sortbench.txt`, `bigpage.txt`; A = SQLite 3.26,
M = PG master, R = PG raw-name-sort, medians):

| request | A | M | R |
|---|---|---|---|
| page 1, 50, `sort=name` (bench.py's case) | 3559 | 3445 | **650 ms** |
| page 500, 50, `sort=-name` | 3455 | 3562 | **658 ms** |
| page 1, 500, `sort=name` | 3509 | 3598 | **748 ms** |
| 5000-row page, `sort=name`, keys=handle | 3481 | 3706 | **1366 ms** |
| **53k-row page**, `sort=name`, keys=handle | 3996 | 4361 | 8943 ms ⚠ |
| 53k-row page, `sort=gramps_id` (code unchanged) | 5278 | 8810 | 8625 ms |

**5.3x faster for any normal page, and 5.5x faster than SQLite today.**
Order parity (`results/sortparity.txt`): the **full 53,658-person order**
for `name`, `-name` and `name,-change` is identical between master,
raw-name-sort and SQLite, and `bench2.py parity` (counts plus the I0511
profile) is OK. 58 new tests (`tests/test_sort_raw_name.py`) cover 16
edge-case names: empty parts, prefixes, connectors including `-`,
patronymics, the built-in `sort_as` values (default, FN, FNLN, LNFNP, and
the inactive PTFN), active, inactive and unknown custom formats, a changed
tree default, and non-ASCII. The names run under both the built-in and
custom tree formats, and the example tree is sorted with and without
`RestrictedDb`.

**Known regression, caused by the existing paged path, not by this patch.**
A single page that holds *all* 53k people gets slower (4.4 → 8.9 s). The
paged path (`base.py:658-670`) fetches each object of the page with its own
`get_person_from_handle` query. Upstream master already behaves this way
for its SQL-paged `sort=gramps_id` (8.8 s on PG versus 5.3 s on SQLite,
last row of the table). This patch only routes `sort=name` onto the same
path. The fix belongs there: read the page with `get_raw_person_data_many`
(the `future_gramps/raw_data_many.py` backport) rather than one query per
handle. The frontend pages at 20-100 rows, so this only hits API clients
that ask for everything in one page.

**Risk: low-medium.** `raw_sorted_name` calls `NameDisplay._gen_cooked_func`
(protected API) and shares Gramps' class-level `format_funcs` cache, as
`format_str` does. If Gramps changes the internals of its name formatting,
the parity tests fail rather than the order changing silently.
**SQLite: yes, equally** (the same ~2.9 s of Python is saved).
**Owner: webapi**, plus a core bug report for `raw_sorted_name`.

### 5. Undo DB URL is formatted by hand (undo-url) — impact: correctness, effort: trivial

**Root cause.** `dbloader.py:227` builds
`f"postgresql+psycopg2://{username}:{password}@{host}:{port}/{dbname}"`.
That breaks for passwords containing `@ / : #`, for Unix-socket host
directories (the cause of the "writes broke" result in the Unix-socket
experiment), and for trees with no port (`:None`).

**Fix (prototype `perf/undo-url`).** `postgres_undo_url()` with
`sqlalchemy.engine.URL.create`. A socket directory goes in as
`?host=/dir`, as libpq expects. Four new tests. **Owner: webapi.** Merging
this makes the Unix-socket finding (reads 15-25% faster) usable.

### 6. `json_data` is `text`, not `jsonb` — impact: none measured today, effort: large. **Not recommended now.**

Server time is 1-11 ms per request. Indexing inside JSON would only help
SQL-side filtering (`object_query.py`), which already uses secondary
columns. Revisit only if filters move into SQL (Aaron's spec F4.1).

### 7. Upstream CI silently skips every PostgreSQL test — impact: test coverage, effort: trivial

`tests/conftest.py` (upstream #1202) deletes all `GRAMPSWEB_*` environment
variables, `GRAMPSWEB_TEST_POSTGRES_URL` included. Upstream master
therefore reports *3409 passed, 21 skipped*, and the skipped tests are the
SharedPostgreSQL ones. The lab runner (`testrun.sh`) keeps
`GRAMPSWEB_TEST_*`, and with that all PG tests pass on master and on every
prototype. Worth an upstream issue, with Aaron's OK.

## Already ruled out (from the morning runs)

Server tuning (jit, random_page_cost, synchronous_commit, shared_buffers),
ANALYZE and PgBouncer don't help. That matches the diagnosis: the time is
in round trips and Python, not in the planner or I/O.

## Final bench

`results/final2.txt`: one clean run, all four columns in the same run,
bench.py's measurements, medians.

| measurement | A: SQLite 3.26 | PG master | PG write-path | PG combined |
|---|---|---|---|---|
| person profile (30 random) | 11.5 | 26.4 | 26.4 | **10.1** ms |
| I0511 full profile | 34.9 | 95.6 | 89.5 | **43.2** ms |
| people page 50, `sort=name` | 3428 | 3590 | 3600 | 3483 ms |
| families page 50 | 39.9 | 40.7 | 40.2 | **24.3** ms |
| all 53k people, handles only | 3887 | 3747 | 3823 | 3699 ms |
| filter: I0511's ancestors | 225 | 502 | 460 | **317** ms |
| filter: one surname (full scan) | 2351 | 6006 | 5998 | 6285 ms |
| **write p50 / p95 (4 readers)** | 46 / 50 | 542 / 559 | **64 / 73** | **28 / 51** ms |
| read p50 / p95 during writes | 15 / 19 | 37 / 52 | 38 / 54 | **15 / 18** ms |

B (PG 3.26.0, production code) is the same as PG master within noise; see
the 7-way table at the top. The full-scan surname filter is unchanged: it
is bound by Python deserializing 53k people in Gramps' filter engine
(finding 4's cost, in a different code path). The next lever there is
pushing the rule into SQL, as `object_query.py` already does for its own
query language.

## Test results (lab image, `tools/testrun.sh`, pytest -n 8, PG tests enabled)

| branch | SHA | result |
|---|---|---|
| master | 7af6fc6 | 3409 passed, 21 skipped (upstream conftest; see finding 7) |
| perf/write-path | cf04b34 | 3455 passed, 0 failed |
| perf/tree-open | 20760fb | 3463 passed, 0 failed |
| perf/read-cache | e9896b4 | 3452 passed, 0 failed |
| perf/combined | 533bae4 | 3469 passed, 0 failed |
| perf/undo-url | 4a396f2 | 3450 passed, 0 failed |
| perf/raw-name-sort | db31349 | 3504 passed, 0 failed (58 new) |

## Relation to the July 2026 spec (`preserve/aaron-july-2026-perf`)

F2.1 (drop the second sorted handle query) and F2.2 (batch family fetches)
target the same N+1/whole-table patterns as findings 3 and 4. Upstream has
since added SQL paging for `gramps_id`/`change` sorts
(`page_handles_in_sql`), which covers F2.1 for the default sort. F3.x
(response cache invalidation) is orthogonal to this work and stacks with
it. None of the July commits conflict with the prototypes conceptually.
They do conflict textually with upstream (12 files), so nothing was
cherry-picked.

## Suggested order of adoption

1. write-path (biggest win, smallest diff). 2. raw-name-sort (5x on the
people list, both backends, webapi-only). 3. undo-url (bug fix).
4. read-cache. 5. tree-open. 6. Next prototype: batch-read the objects of a
paged list (`base.py:658-670`) with `get_raw_person_data_many`. That fixes
finding 4's 53k-row-page regression and upstream's existing `gramps_id` one.
Each core-owned piece should eventually become a Gramps PR, after Aaron's
OK.

## Follow-up: batch-read paged list pages (card t_c47a13b9)

Branches: `perf/batch-page-reads` (off master, ff3f028) and
`perf/combined-v2` (combined + raw-name-sort + batch-page-reads, 1c94683).
Lab ports: 5116 and 5117.

### Root cause

- `api/resources/base.py:658-670` on master@7af6fc6 (the paged path), and
  `:683-692` (the filter path), call `get_<class>_from_handle` once per
  row. On SharedPostgreSQL that is one `SELECT ... WHERE handle = ? AND
  treeid = ?` round trip per object.
- master already has a batch read: `future_gramps/raw_data_many.py`, the
  gramps#2574 backport. Two reasons it never helped here:
  1. `dbapi_get_raw_data_many` deliberately falls back to one query per
     handle when a subclass overrides `_get_raw_data`. The SharedPostgreSQL
     addon (lab/prod v0.1.24, `shareddbapi.py:1217`) overrides it to scope
     reads by `treeid`, and it has no `_get_raw_data_many` of its own. The
     addon's `maintenance/gramps60` branch has one (`shareddbapi.py:1303`),
     but that is not in a release we run.
  2. `RestrictedDb` (`api/access/db.py:568`) exposed its batched,
     visibility-checked `__get_raw_many` only for Person and Family.

### Fix

1. `future_gramps/shared_raw_data_many.py` holds a verbatim copy of the
   addon's scoped `_get_raw_data_many` (`WHERE handle IN (...) AND treeid
   = ?`, 500 handles per query). `dbloader.py` attaches it to the
   SharedPostgreSQL class right after `make_database`, and only if the
   class doesn't define its own. It becomes a no-op once the addon ships
   that method.
2. `RestrictedDb` exposes `get_raw_<table>_data_many` and
   `_get_raw_data_many` for all 9 classes. Tags pass straight through to the
   base db.
3. `GrampsObjectResourceHelper.get_objects_from_handles` does one batch
   read, then `data_to_object`, and returns the objects **in input handle
   order**, leaving out missing or hidden ones. Gramps `ProxyDbBase`
   handles, and dbs without a batch read, fall back to the old per-row
   loop. The paged and filter paths use it. The explicit `handles=`
   parameter still loops per row on purpose.

Tests:
- `tests/test_endpoints/test_batch_page_reads.py`: no per-object read on
  any of the 10 list endpoints, page order, and batched equal to
  one-by-one for owner, guest and filters.
- `tests/test_access.py`: the batch read of every class equals the
  one-by-one read on the privacy canary tree.
- `tests/test_shared_postgresql.py`: pages stay in their own tree, and
  Note, Event and Place each take 1 query.
- `test_paging_sort.py::test_object_deleted_while_loading_page` now
  simulates the delete in the batch read.

### Numbers (lab PG, warm, median)

`pagebench.py`, in ms:

| case | master | raw-name-sort | batch-page-reads | combined-v2 |
|---|---|---|---|---|
| people 53k page, sort=name | 4110 | 8852 | 4038 | **6018** |
| people 53k page, sort=gramps_id | 8746 | 8389 | 5260 | 5068 |
| people 53k page, unsorted (default gramps_id) | 8453 | 8330 | 5190 | 5258 |
| people 53k, no page (iter path, untouched) | 3991 | 3619 | 3634 | 3612 |
| people page 50, sort=name | 3539 | 640 | 3243 | 628 |
| people page 500, sort=name | 3679 | 724 | 3567 | 682 |
| people page 500, sort=gramps_id | 208 | 216 | 169 | 149 |
| families page 50 / 500 | 43 / 109 | 41 / 107 | 36 / 69 | 20 / 54 |
| families all (16.6k), one page | 1983 | 1973 | 811 | 844 |
| events page 50 / 500 | 67 / 122 | 66 / 120 | 63 / 84 | 47 / 67 |
| events all (184k), one page | 19503 | 19064 | 5895 | 5827 |
| notes page 50 / 500 | 48 / 93 | 47 / 91 | 44 / 55 | 26 / 39 |
| notes all (74k), one page | 5646 | 5846 | 1346 | 1331 |
| places / sources / citations / media page 500 | 100 / 79 / 139 / 98 | 104 / 78 / 142 / 95 | 61 / 44 / 102 / 56 | 46 / 28 / 84 / 41 |

The original 9 `bench2` measurements, in ms:

| measurement | master | raw-name-sort | batch | combined-v2 |
|---|---|---|---|---|
| person profile (30 random) | 27.0 | 26.7 | 26.9 | 10.5 |
| I0511 full profile | 91.3 | 88.8 | 90.3 | 45.7 |
| people page 50, sorted | 3565 | 640 | 3441 | 621 |
| families page 50 | 41.2 | 40.0 | 36.7 | 19.9 |
| all 53k people, handles only | 3753 | 3646 | 3670 | 3853 |
| filter: I0511 ancestors | 513 | 461 | 384 | 305 |
| filter: surname (full scan) | 6113 | 6008 | 6078 | 6273 |
| write p50 under reads | 530 | 537 | 538 | 28 |
| read p50 under writes | 37 | 39 | 45 | 14 |

Small-page gains are 10–50 ms. Whole-table pages are 1.6–3.3x faster:
events 19.5 s → 5.9 s, notes 5.6 s → 1.3 s. The batch read changes
nothing on the unpaged iter path and the full-scan filter (±3–5 %, within
noise).

### Regression check: NOT fully gone

- With `sort=name`, a 53k single page on **combined-v2 takes 6.0 s against
  4.1 s on master**. Last run, raw-name-sort took 8.9 s, so the gap has
  shrunk. It has not closed.
- batch-page-reads alone is on par with master (4.0 s).
- **Hypothesis, not verified:** on the raw-name-sort path the page is
  sorted from `_iter_raw_data`, a full table read. The batch read then
  reads all 53k rows a second time. Master has no raw name sort, so it
  sorts loaded objects in a single read.
- A likely fix: when the page covers most of the table, reuse the raw data
  of the sort pass instead of reading it again. The cost only shows up on
  near-whole-table pages. Pages of 50 or 500 are 5–6x faster than master.

### Parity (all identical to master)

- `bench2 parity` on 5110, 5115, 5116 and 5117: object counts and the full
  I0511 profile (34786 B) are byte-identical.
- The full 53k handle order is IDENTICAL for name, -name, gramps_id,
  -gramps_id and name,-change on all three variants.

### pytest (lab image, PG tests enabled via `GRAMPSWEB_TEST_*`)

- batch-page-reads: 3457 passed, 0 failed.
- combined-v2: 3538 passed, 0 failed.

### Risk

- **Visibility.** The batch read for guests goes through `RestrictedDb.
  __get_raw_many`, which already served Person and Family. Tests check it
  against the one-by-one read for every class.
- **Order.** It is rebuilt from the input handle list, so the SQL `IN` order
  doesn't matter.
- **Tree scoping.** The patch reads with `AND treeid = ?`, covered by the
  two-tree PG test. It is only attached when the addon lacks the method, so
  it can't shadow a newer addon.
- **Memory.** A whole-table page keeps the raw data of one page (≤
  pagesize objects) in a dict. The old loop held the same objects.

### Ownership

- SharedPostgreSQL addon: the scoped `_get_raw_data_many` is already
  upstream on `maintenance/gramps60`. It only needs a release; the webapi
  patch is a stop-gap.
- Core: none new. The gramps#2574 backport is reused.
- webapi: the `RestrictedDb` exposure and `get_objects_from_handles`.

## Follow-up, round 2: large pages (card t_c47a13b9, review #117)

Branches: `perf/batch-page-reads` @ `fcc0425`, `perf/combined-v2` @ `82bcf2d`.
**The regression is gone.** A 53k `sort=name` single page on combined-v2
now takes **4.0 s, against 4.2 s on master**.

### Correction: the "read twice" hypothesis above was wrong

The section above put the 6.0 s down to the raw name sort reading the
table and the batch read reading it again. The reviewer's probe disproved
that:

- The same request with `pagesize=1` takes **623 ms** on combined-v2,
  against 3606 ms on master.
- So the whole raw sort pass costs about 0.6 s. The other ~5.2 s went to
  reading and building the 53k-row page itself.

In-container profiling (`docker exec … python -` probes, lab PG, 53,658
people) split those 5.2 s into two causes.

1. **GC pressure from collecting before converting**
   (`base.py:173` at ff3f028: `found = dict(read_many(...))`, followed by
   `data_to_object` per row).
   - All 53k raw `DataDict`s were alive while 5.7M nested objects were
     built, so every cyclic GC pass walked them too.
   - Owner, whole table:

     | read | time | GC passes |
     |---|---|---|
     | collect, then convert | 4099 ms | 2342 |
     | convert while streaming | 3123 ms | 1270 |
     | `iter_people` | 3059 ms | 1274 |

   - With `gc.disable()`, all three take 1.6–1.9 s.

2. **IN-list point reads lose to a sequential scan on large pages, mainly
   for guests.**
   - `RestrictedDb.__get_raw_many` also looks up visibility, a batch at a
     time.
   - Both columns below convert while streaming; only the read differs
     (ms, people):

     | page share | owner, by handle | owner, scan | guest, by handle | guest, scan |
     |---|---|---|---|---|
     | 0.25 | 837 | 1163 | 1437 | 2058 |
     | 0.50 | 1753 | 1938 | 3508 | 2889 |
     | 0.75 | 2661 | 2759 | 5352 | 3831 |
     | 1.00 | 3655 | 3578 | 7308 | 4724 |

   - Events (184k) show the same crossover: the scan wins from 0.5 for a
     guest and from about 0.75 for an owner.

A third, smaller cost remains for a near-whole page that SQL can't sort,
such as `sort=name`. The raw sort reads the table once for the keys, and
the page read reads it again.
- The object path reads once and sorts loaded objects: about 4.0 s for an
  owner and 5.3 s for a guest, whatever the page size.
- Raw sort plus page read costs the same at about 85 % of the table for an
  owner and about 50–75 % for a guest. Beyond that it is slower.

### Fix (both new commits on `perf/batch-page-reads`, merged cleanly into combined-v2)

All changes are in `gramps_webapi/api/resources/base.py` (line numbers at
fcc0425):

- `get_objects_from_handles` (`:199`) **converts while streaming** (`:226`).
  The output is still rebuilt from the input handle list, so the order is
  the page order.
- **Large-page scan.**
  - When the page holds ≥ `SCAN_PAGE_SHARE` = 0.5 of its table (`:90`), the
    rows come from `_scan_raw_data` (`:110`): the database's own
    `_iter_raw_data`, filtered to the page handles.
  - That is the same scan a full listing uses. On SharedPostgreSQL it is
    tree-scoped (`WHERE treeid = ?`). On `RestrictedDb` it is
    visibility-filtered and sanitised (`__iter_raw`).
  - So privacy and tree scope are those of `iter_people` and friends.
  - The filtered-list path passes its total, so a filter matching most
    objects is scanned too.
- **Object sort for near-whole pages.**
  - When SQL can't page the request and the page is ≥
    `OBJECT_SORT_PAGE_SHARE` = 0.8 of the table (`:97`, `:736-740`), the
    raw sort is skipped.
  - The request falls through to the existing one-pass path: read all
    objects, then `sort_objects`, then slice.
  - That is exactly what master does for every such page, so these pages
    cannot be slower than master by construction.
- `_get_objects_one_by_one` takes the same arguments, so tests can swap the
  two.

Tests (all in the lab image with PG enabled):

- `tests/test_endpoints/test_batch_page_reads.py::TestLargePageReads`:
  - Only pages of ≥ 0.5 of the table are scanned (owner and guest, all 10
    endpoints).
  - A 60 % page read by scan equals the same page read by handle and equals
    the head of the full sorted list (owner and guest, all endpoints,
    `gramps_id` and `-change`).
  - With SQL paging off, a 50 % page is raw-sorted and a 100 % page is
    sorted as objects, and both equal slices of the full list.
  - An `Everyone` filter is scanned, and equals the list read by handle.
- `TestLargeShare` covers the threshold and page-length edge cases.
- `tests/test_shared_postgresql.py::test_paged_lists_read_own_tree_in_batches`
  now runs under both strategies (never scan / always scan). Each tree sees
  only its own people and notes.

### Numbers (lab PG, warm, median; ms)

`pagebench.py`, `bigpage.py` and `sortparity2.py`. Ports: 5110 = master,
5115 = raw-name-sort, 5116 = batch-page-reads @ fcc0425, 5117 = combined-v2
@ 82bcf2d.

| case | master | raw-name-sort | batch-page-reads | combined-v2 |
|---|---|---|---|---|
| people 53k page, sort=name | 4169 | 9017 | 3887 | **4012** |
| people 53k page, sort=gramps_id | 8677 | 8589 | 3848 | 3864 |
| people 53k page, no sort | 8791 | 8423 | 3965 | 3782 |
| people 53k, no page (iter path) | 3761 | 3734 | 3559 | 3872 |
| people page 50, sort=name | 3514 | 647 | 3531 | 627 |
| people page 50, sort=gramps_id | 78 | 78 | 73 | 56 |
| people page 500, sort=name | 3630 | 733 | 3512 | 684 |
| people page 500, sort=gramps_id | 206 | 216 | 163 | 145 |
| families page 50 / 500 | 43 / 122 | 41 / 108 | 36 / 70 | 20 / 56 |
| families all, one page | 1925 | 1949 | 619 | 617 |
| events page 50 / 500 | 69 / 128 | 69 / 123 | 64 / 84 | 46 / 67 |
| events all (184k), one page | 19291 | 19418 | 4503 | 4508 |
| notes page 50 / 500 | 48 / 99 | 50 / 98 | 45 / 57 | 27 / 40 |
| notes all (74k), one page | 5581 | 5410 | 1015 | 974 |
| places / sources / citations page 500 | 101 / 80 / 141 | 102 / 79 / 139 | 62 / 45 / 103 | 45 / 28 / 85 |
| repositories / media page 500 | 29 / 94 | 29 / 92 | 28 / 59 | 10 / 41 |
| 5000 page, sort=name (`bigpage`) | 4014 | 1353 | 3477 | 895 |

The 9 bench2 measurements (`bench2.py bench 5110 5115 5116 5117`):

| measurement | master | raw-name-sort | batch-page-reads | combined-v2 |
|---|---|---|---|---|
| person profile (30 random) | 28.0 | 27.3 | 27.6 | 10.5 |
| full profile (I0511) | 93.3 | 92.6 | 90.0 | 42.9 |
| people page 50, sorted | 3500 | 655 | 3669 | 631 |
| families page 50 | 40.6 | 41.1 | 37.1 | 20.0 |
| all 53k people, handles only | 3778 | 3704 | 3810 | 3791 |
| filter: ancestors of I0511 | 477 | 488 | 396 | 302 |
| filter: surname (full scan) | 6116 | 6023 | 6054 | 6155 |
| under writes: write p50 | 531 | 536 | 537 | 29 |
| under writes: read p50 | 38 | 39 | 47 | 14 |

- **The "under writes" read p50 of 47 ms on batch-page-reads is noise.**
  That row reads `/api/people/<handle>?profile=self`, which this branch
  doesn't touch.
  - A re-run of 5116 against 5110 gave 40 ms against 32 ms.
  - 5110 then managed only 1044 reads in the window, against 2085 on 5116,
    so the two endpoints were not under equal load.
  - Treat it as within the bench's run-to-run noise. It is not a
    regression.
- **Unchanged by this branch (±3 %):** the unpaged iter path and the
  full-scan filter. Neither uses `get_objects_from_handles`'s paged
  callers.
- **combined-v2 "people page 50, sort=name"** is raw-name-sort's gain. It is
  unaffected, because 50 rows are far below both thresholds.

### Parity (all identical to master)

- `bench2 parity 5110 5115 5116 5117` gives PARITY OK. Object counts and the
  full I0511 profile (34786 B) are byte-identical.
- `sortparity2.py`: the full 53k handle order is IDENTICAL to master for
  name, -name, gramps_id, -gramps_id and name,-change, on 5115, 5116 and
  5117.

### pytest (lab image, `testrun.sh`, `-n 8`, PG tests enabled via `GRAMPSWEB_TEST_*`)

- batch-page-reads @ fcc0425: **3465 passed, 0 failed, 0 skipped**.
- combined-v2 @ 82bcf2d: **3546 passed, 0 failed, 0 skipped**.

### Risk

- **Thresholds are lab-tuned.**
  - 0.5 and 0.8 come from one 53k/184k tree on one networked PG.
  - On a much smaller tree both strategies take milliseconds, so the choice
    doesn't matter.
  - On SQLite the scan and the batch read are both local. The SQLite
    variants were not re-measured in this round.
  - The constants are module-level, so they are easy to tune or override.
- **Privacy on the scan path.** It reuses `_iter_raw_data`, the same method
  the unpaged list uses for guests. The new tests compare it with the
  by-handle read for a guest, on every class.
- **Proxy databases.** `ProxyDbBase` handles still fall back to the
  one-by-one read before either strategy applies, so nothing changes for
  them.
- **Concurrent deletes.** The scan, like the batch read, simply leaves out
  handles that no longer exist. `test_object_deleted_while_loading_page`
  still passes, because a 5-row page is below both thresholds. The scan
  path skips missing rows the same way, by construction (`if handle in
  found`).
- **Memory.** Converting while streaming holds one object per page row and
  no raw-data copy. That is less than before, and the same as the old
  per-row loop.

### Ownership

- **webapi only.** Both new behaviours live in `api/resources/base.py`.
- No core or addon change is needed beyond what the section above lists:
  the addon's scoped `_get_raw_data_many` still needs a release.
- **Core observation, not reported upstream.** `json_utils.data_to_object`
  is GC-heavy for large batches. `iter_people` pays the same ~1.5 s of GC on
  53k people.
  - A core-side `gc.freeze()` or a batch-friendly constructor could speed
    up every whole-table read.
  - This is left here as a note, per the no-upstream rule.

## Follow-up: `GET /people/?pagesize=1` takes ~42 s on every backend (card t_a2657860)

### Root cause (webapi): `pagesize` without `page` is ignored, so the whole table is returned

`/api/people/?pagesize=1` returns **all 53,658 people** (80,954,706 B of JSON,
`X-Total-Count 53658`). That is why it costs the same on SQLite, master PG and
combined-v2: the time goes to Python serialisation, not to the database.

- `api/resources/base.py:497-508` (master 7af6fc6): `page` defaults to `0`
  ("If omitted, all results are returned"). `pagesize` defaults to 20, but it
  only applies "when pagination is active".
- `base.py:628`: the paged path runs only when `page > 0`. Otherwise
  `:694-698` loads every object, `:706` sorts them all, `:710` skips the
  slice, and `:714-719` serialises all of them.
- All of this is webapi code. Gramps core and the addon only do what they're
  asked.

**Evidence** (tachikoma-1, in-container: `tools/phasetime.py`, cProfile via
`reqprof.py`, and `sqlcount.py`):

| | master 5110 | combined-v2 5117 |
|---|---|---|
| `?pagesize=1`, in-process total | 9.2-9.4 s | 9.0-9.4 s |
| … `emit.response` (81 MB of JSON) | 5.9 s | 5.9 s |
| … load + sort (`_iter_objects`, `data_to_object`) | 3.3-3.5 s | 3.2-3.5 s |
| SQL statements / server time | 48 / 173 ms (one `SELECT handle, json_data FROM person` is 167 ms) | same shape |
| `?pagesize=1&page=1` | 72 ms, 945 B | 55-70 ms, 945 B |

- cProfile: `emit.extract_objects` makes 4.7M recursive calls and 42M
  `isinstance` calls. The DB is under 2% of the request.
- The "unsorted default" hypothesis is **rejected**: `page=1` with no sort
  uses `gramps_id`, which is paged in SQL and takes 55-75 ms.

**What the frontend sends** (gramps-web @ e7c4f01):
- List views always send `page`: `GrampsjsViewObjectsBase.js:1036`, with
  `pagesize=24` and default `sort=-change`.
- The only bare-`pagesize` request is `/api/tags/?pagesize=500` (`tags.js:21`,
  `GrampsjsViewAdminSettings.js:1180`).
- So the UI never hits the slow path. API clients and scripts do, for example
  CUTOVER §6's `?pagesize=20&profile=all`, which took 18.6 min.

### Fix: `perf/default-page`, 2 commits on master, merged into `perf/combined-v3`

**402707d: a bare `pagesize` means page 1.** A `post_load` on
`GrampsObjectsQueryArgs` sets `page=1` when `pagesize` comes without `page`.
- `pagesize` loses its `load_default`, so the hook can tell whether the client
  sent it.
- 20 is applied in the hook and still advertised in OpenAPI
  (`metadata.default`); `openapi.json` shows `default: 20` as before.
- Sending neither `page` nor `pagesize` still returns everything.

**c7e4a96: a table-sized bare `pagesize` stays unpaged.** If the implied page
holds the whole visible table (`get_number_of_<objects>() <= pagesize`), it is
served on the unpaged path.
- Why: in the first round, `?keys=handle&pagesize=60000` (bench2's "all 53k
  people, handles only") went from 4.1 s to 9.0 s on default-page. Page 1 of
  it is the whole table, and master's paged path reads that one object at a
  time.
- The count is only taken when the page was implied.

**combined-v3** is v2 82bcf2d plus `--no-ff` merges of default-page.
- The one conflict was two constant blocks added at the same spot; both were
  kept.
- The v3-vs-v2 `gramps_webapi/` diff is the same as default-page vs master.
- v2 itself is untouched.

### Numbers (lab PG, warm, median, in ms unless stated; `tools/defaultpage.py`, `results/t_a2-defaultpage.txt`)

| request | master 5110 | default-page 5118 | combined-v2 5117 | combined-v3 5119 |
|---|---|---|---|---|
| **`/api/people/?pagesize=1`** | 9815 ms, 81 MB, 53658 items | **81 ms**, 945 B, 1 item | 9386 ms, 81 MB | **54 ms**, 945 B, 1 item |
| `/api/people/?pagesize=20` | 9719 | **75** | 9742 | **54** |
| `/api/people/?pagesize=1&page=1` | 71 | 69 | 52 | 50 |
| `?pagesize=50&page=1&sort=name` | 3628 | 3516 | 638 | 634 |
| FE people p1/24, `sort=-change` (default) | 93 | 92 | 69 | 69 |
| FE people p1/24, `sort=name` | 3592 | 3346 | 644 | 646 |
| FE families / events / notes p1/24 `-change` | 101 / 106 / 46 | 99 / 102 / 44 | 63 / 68 / 26 | 64 / 69 / 25 |
| FE tags `?pagesize=500` (no page) | 27 | 26 | 9 | 9 |
| no page, no pagesize, `keys=handle` | 3887 | 3716 | 3895 | 3919 |

- The card's request is about 120x faster on default-page and 170x faster on
  combined-v3.
- The UI's default request (page 1 of 24, `-change`) was never slow, and it
  is unchanged.
- `pagebench` and `bigpage` after c7e4a96 (`results/t_a2-pagebench.txt`,
  `t_a2-bigpage.txt`): "people 53k, no page (iter path)" is 3960 / **3738** /
  4060 / 3803 ms. Every other row is within ±10% of its base (master for 5118,
  v2 for 5119).

### Parity

- `bench2 parity 5110 5118 5117 5119`: **PARITY OK**. Counts and the full
  I0511 profile (34786 B) are identical.
- `tools/pageparity.py` (new), run as 5110→5118 and 5117→5119:
  - **56 unchanged URLs are byte-identical**, including `X-Total-Count`. They
    cover all 10 classes: no page and no pagesize, a huge pagesize, explicit
    pages with and without sort, `sort=name`, `dates`, `gramps_id` and
    `/metadata/`. One of them returns 422 on both sides.
  - **22 bare-pagesize URLs equal their explicit `page=1` twin** on the
    reference: `pagesize=1`, `pagesize=20&sort=-change`, `sort=name` and
    `rules`.
  - Both runs: **PAGEPARITY OK**.

### pytest (lab image, `testrun.sh`, `-n 8`, PG tests enabled)

- default-page @ c7e4a96: **3453 passed, 0 failed, 0 skipped**.
- combined-v3 @ 951d43f: **3553 passed, 0 failed, 0 skipped** (v2's 3546 plus
  7 new).
- The new `tests/test_endpoints/test_pagesize_without_page.py` was RED on the
  master image (11 subtests failed) and is GREEN after the fix.

### Behaviour change and risk

- **This is an API contract change.** `?pagesize=N` without `page` used to
  return everything; now it returns N items.
  - A client that relied on a small `pagesize` returning everything now gets
    one page. `X-Total-Count` still holds the full total, so it can tell, and
    page on.
  - The frontend always sends `page`, and its tags request uses 500, so it is
    unaffected.
- **"Covers the table" costs one count**, and only for an implied page. On a
  `RestrictedDb` (guest) that count is the visible-handle set, which the list
  builds anyway.
- **Not changed:** `/transactions/history/` and `/search/`, which already
  default to `page=1`, and `/users/`, timelines and other list schemas that
  keep "no page = all".

### Ownership

- Webapi only (`api/resources/base.py`).
- Not reported upstream, per the hard rules.
