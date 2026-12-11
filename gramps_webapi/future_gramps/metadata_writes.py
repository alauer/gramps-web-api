#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026       Gramps Web API contributors
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.
#

"""Write only the metadata and gender statistics that changed on close.

`DbGeneric.close()` calls `_set_all_metadata()`, which writes all 38
metadata settings, each with its own SELECT, UPDATE, BEGIN and COMMIT. After
any commit it also rewrites the whole gender statistics table: one DELETE
and then one INSERT per given name, which is 5,566 statements for a tree with
53k people. Gramps Web API opens and closes the tree for every write
request, so a request that adds one note costs about 5,800 statements. On a
networked PostgreSQL server that's ~450 ms of round trips, compared with
~45 ms of actual server time.

This patch remembers what `load()` read and, on close, writes only the
settings whose serialized value differs, and only the gender statistics of
the given names whose counts differ, all in one transaction. If nothing
changed, close issues no statement at all.

Why compare serialized values: `Researcher` and the bookmark lists don't
define equality, and the serialized form is exactly what would be written.

A side benefit for multi-worker servers: the full rewrite overwrote other
workers' concurrent changes to every setting and every name count with this
worker's stale copy. Now only what this worker changed is written.

Not proposed to Gramps core yet. Remove once a pinned Gramps version writes
metadata and gender statistics incrementally.
"""

from __future__ import annotations

import logging
from typing import Any

from gramps.gen.db.generic import DbGeneric

LOG = logging.getLogger(__name__)

# attribute names on the database instance; prefixed so they can't clash
# with anything Gramps itself defines
SAVED_METADATA = "_webapi_saved_metadata"
SAVED_GENDER_STATS = "_webapi_saved_gender_stats"

# above this share of changed names, rewriting the whole table is cheaper
FULL_REWRITE_FRACTION = 0.25

_original_load = DbGeneric.load


def metadata_to_save(db: DbGeneric) -> list[tuple[str, Any]]:
    """Return the settings `_set_all_metadata()` writes, in the same order."""
    return [
        ("version", str(db.VERSION[0])),
        ("name_formats", db.name_formats),
        ("researcher", db.owner),
        ("bookmarks", db.bookmarks.get()),
        ("family_bookmarks", db.family_bookmarks.get()),
        ("event_bookmarks", db.event_bookmarks.get()),
        ("place_bookmarks", db.place_bookmarks.get()),
        ("repo_bookmarks", db.repo_bookmarks.get()),
        ("source_bookmarks", db.source_bookmarks.get()),
        ("citation_bookmarks", db.citation_bookmarks.get()),
        ("media_bookmarks", db.media_bookmarks.get()),
        ("note_bookmarks", db.note_bookmarks.get()),
        ("event_names", db.event_names),
        ("fattr_names", db.family_attributes),
        ("pattr_names", db.individual_attributes),
        ("sattr_names", db.source_attributes),
        ("marker_names", db.marker_names),
        ("child_refs", db.child_ref_types),
        ("family_rels", db.family_rel_types),
        ("event_roles", db.event_role_names),
        ("name_types", db.name_types),
        ("origin_types", db.origin_types),
        ("repo_types", db.repository_types),
        ("note_types", db.note_types),
        ("sm_types", db.source_media_types),
        ("url_types", db.url_types),
        ("mattr_names", db.media_attributes),
        ("eattr_names", db.event_attributes),
        ("place_types", db.place_types),
        ("cmap_index", db.cmap_index),
        ("smap_index", db.smap_index),
        ("emap_index", db.emap_index),
        ("pmap_index", db.pmap_index),
        ("fmap_index", db.fmap_index),
        ("lmap_index", db.lmap_index),
        ("omap_index", db.omap_index),
        ("rmap_index", db.rmap_index),
        ("nmap_index", db.nmap_index),
    ]


def serialized_metadata(db: DbGeneric) -> dict[str, Any]:
    """Return the settings to save, serialized as they would be written."""
    to_metadata = db.serializer.object_to_metadata
    return {key: to_metadata(value) for key, value in metadata_to_save(db)}


def gender_stats_are_loaded(db: DbGeneric) -> bool:
    """Whether the gender statistics were read, see `fast_load`.

    If they never were, nothing can have changed them.
    """
    loaded = getattr(db, "webapi_gender_stats_loaded", None)
    return True if loaded is None else loaded()


def remember_gender_stats(db: DbGeneric, stats) -> None:
    """Remember the gender statistics as stored in the database."""
    # a shallow copy suffices: the values are immutable tuples
    setattr(db, SAVED_GENDER_STATS, dict(stats.stats))


def remember_saved_state(db: DbGeneric) -> None:
    """Remember the metadata and gender statistics as stored in the database."""
    setattr(db, SAVED_METADATA, serialized_metadata(db))
    if gender_stats_are_loaded(db):
        remember_gender_stats(db, db.genderStats)


def load(self, directory, *args, **kwargs):
    """Load the database and remember what it holds."""
    result = _original_load(self, directory, *args, **kwargs)
    if self.db_is_open:
        remember_saved_state(self)
    return result


def changed_metadata(db: DbGeneric) -> dict[str, Any]:
    """Return the serialized settings that differ from the saved ones."""
    saved = getattr(db, SAVED_METADATA, None) or {}
    current = serialized_metadata(db)
    return {
        key: value
        for key, value in current.items()
        if key not in saved or saved[key] != value
    }


def changed_gender_stats(
    db: DbGeneric,
) -> tuple[dict[str, tuple[int, int, int]], list[str]]:
    """Return the given names whose counts changed, and those removed."""
    saved = getattr(db, SAVED_GENDER_STATS, None)
    current = db.genderStats.stats
    if saved is None:
        return dict(current), []
    changed = {
        name: counts for name, counts in current.items() if saved.get(name) != counts
    }
    removed = [name for name in saved if name not in current]
    return changed, removed


def tree_scope(db: DbGeneric) -> tuple[str, list[Any]]:
    """Return the SQL condition and parameters that scope rows to the tree.

    `SharedPostgreSQL` keeps all trees in the same tables, keyed by `treeid`,
    as `gramps_webapi.api.resources.db_backend` detects it, too.
    """
    treeid = getattr(db.dbapi, "treeid", None)
    if treeid is None:
        return "", []
    return " AND treeid = ?", [treeid]


def write_gender_stats_delta(
    db: DbGeneric, changed: dict[str, tuple[int, int, int]], removed: list[str]
) -> None:
    """Replace the rows of the changed and removed names, inside a transaction.

    DELETE + INSERT rather than UPDATE: the table has no unique key, so a
    name can have several rows, and the DB-API wrappers don't expose the
    row count an upsert-by-UPDATE would need.
    """
    scope_sql, scope_params = tree_scope(db)
    treeid_column = ", treeid" if scope_params else ""
    treeid_mark = ", ?" if scope_params else ""
    for name in list(changed) + removed:
        db.dbapi.execute(
            f"DELETE FROM gender_stats WHERE given_name = ?{scope_sql}",
            [name] + scope_params,
        )
    for name, (first, second, unknown) in changed.items():
        # GenderStats keeps (male, female, unknown), but save_gender_stats()
        # writes the first count into the column named "female", and
        # get_gender_stats() reads it back from there. Keep that (consistent)
        # mislabelling, or every name's gender would flip on the next load.
        db.dbapi.execute(
            "INSERT INTO gender_stats "
            f"(given_name, female, male, unknown{treeid_column}) "
            f"VALUES (?, ?, ?, ?{treeid_mark})",
            [name, first, second, unknown] + scope_params,
        )


def has_known_gender_stats_table(db: DbGeneric) -> bool:
    """Whether the backend stores gender statistics in the SQL table we know.

    Other backends keep their own `save_gender_stats()`.
    """
    return hasattr(db, "dbapi") and hasattr(db.dbapi, "execute")


def delta_is_cheaper(db: DbGeneric, changed: dict, removed: list) -> bool:
    """Whether writing only the changed names beats rewriting the table.

    Core SQLite has no index on gender_stats, so each per-name DELETE scans
    the table. After an import, when most names changed, one DELETE of
    everything plus the INSERTs is cheaper.
    """
    saved = getattr(db, SAVED_GENDER_STATS, None)
    if saved is None:
        return False
    return len(changed) + len(removed) <= max(len(saved), 1) * FULL_REWRITE_FRACTION


def _gender_stats_plan(db: DbGeneric) -> tuple[dict, list, bool]:
    """Return (changed names, removed names, whether to rewrite everything)."""
    if not db.has_changed:
        return {}, [], False
    if not gender_stats_are_loaded(db):
        return {}, [], False
    if not has_known_gender_stats_table(db):
        return {}, [], True
    changed, removed = changed_gender_stats(db)
    if changed or removed:
        if not delta_is_cheaper(db, changed, removed):
            return {}, [], True
    return changed, removed, False


def _set_all_metadata(self) -> None:
    """Write the settings and gender statistics that changed since load."""
    metadata = changed_metadata(self)
    gender_changed, gender_removed, full_gender_rewrite = _gender_stats_plan(self)
    if not (metadata or gender_changed or gender_removed or full_gender_rewrite):
        return
    LOG.debug(
        "saving %d settings and %d gender statistics",
        len(metadata),
        len(gender_changed) + len(gender_removed),
    )
    self._txn_begin()
    try:
        for key, value in metadata_to_save(self):
            if key in metadata:
                self._set_metadata(key, value, use_txn=False)
        write_gender_stats_delta(self, gender_changed, gender_removed)
    except Exception:
        self._txn_abort()
        raise
    self._txn_commit()
    if full_gender_rewrite:
        # save_gender_stats() opens its own transaction, and SQLite refuses
        # a nested BEGIN, so this can't share the one above
        self.save_gender_stats(self.genderStats)
    remember_saved_state(self)


def apply_patch() -> None:
    """Make closing the database write only what changed."""
    if getattr(DbGeneric, "_webapi_incremental_metadata", False):
        return
    DbGeneric.load = load
    DbGeneric._set_all_metadata = _set_all_metadata
    DbGeneric._webapi_incremental_metadata = True
