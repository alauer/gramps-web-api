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
