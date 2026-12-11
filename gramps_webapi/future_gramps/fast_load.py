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

"""Make opening a tree cheap: Gramps Web API opens it for every request.

`DbGeneric.load()` was written for a desktop that opens a tree once per
session. Per open, on the lab's SharedPostgreSQL tree with 53k people, it
costs ~24 ms and ~45 statements before a request has done any work:

- the sorted list of all distinct surnames (~6 ms), and the gender
  statistics of all given names (~4 ms). Only person writes and a few
  desktop tools use them; the surnames endpoint queries the database itself.
- 39 metadata settings, each read with its own query (~5 ms).
- two `information_schema` probes, whether the schema and its JSON column
  exist (~4.5 ms on PostgreSQL, where `information_schema` is a slow view).

This patch, applied while `load()` runs:

- defers the surname list and the gender statistics until first use,
- reads all metadata settings with one query,
- for PostgreSQL backends, remembers per process that the schema and its
  JSON column exist, once they do. Only positive answers are kept, keyed by
  the tree directory and its `settings.ini`, so a new or upgraded schema is
  still detected. Not done for SQLite, where the probes are cheap and a
  removed tree's directory name can be reused for a new, empty database.

Schema upgrades (`force_schema_upgrade`) run unchanged.

Not proposed to Gramps core yet (lab prototype, perf/tree-open).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Callable

from gramps.gen.db.generic import DbGeneric
from gramps.gen.lib.genderstats import GenderStats

from . import metadata_writes

LOG = logging.getLogger(__name__)

# marks a value that load() was told to skip, and that is read on first use
_NOT_LOADED = object()

POSTGRES_BACKENDS = frozenset({"PostgreSQL", "SharedPostgreSQL"})

# (tree directory, settings.ini mtime, probe arguments) of schema probes that
# answered True; process-wide, as each worker process opens trees anew
_existing_schema: set[tuple] = set()

_patched_load: Callable | None = None


def clear_schema_cache() -> None:
    """Forget the schema probes, e.g. after a tree's database was replaced."""
    _existing_schema.clear()


# lazy attributes


def _load_gender_stats(db: DbGeneric) -> GenderStats:
    stats = GenderStats(type(db).get_gender_stats(db))
    metadata_writes.remember_gender_stats(db, stats)
    return stats


def _load_surname_list(db: DbGeneric) -> list:
    return type(db).get_surname_list(db)


def _lazy_property(name: str, loader: Callable[[DbGeneric], Any]) -> property:
    """A property whose value is read with `loader` when first used."""
    storage = f"_webapi_lazy_{name}"

    def getter(self):
        value = self.__dict__.get(storage)
        if value is _NOT_LOADED:
            value = loader(self)
            self.__dict__[storage] = value
        return value

    def setter(self, value):
        if isinstance(value, GenderStats) and value.stats is _NOT_LOADED:
            value = _NOT_LOADED
        self.__dict__[storage] = value

    return property(getter, setter, doc=f"{name}, read on first use")


def gender_stats_loaded(self) -> bool:
    """Whether the gender statistics have been read from the database."""
    return self.__dict__.get("_webapi_lazy_genderStats") is not _NOT_LOADED


# reading the metadata with one query


def _reads_metadata_like_dbapi(db: DbGeneric) -> bool:
    """Whether `_get_metadata` is the core DBAPI or SharedDBAPI one.

    Only then do we know the table it reads. Checked by name, since the
    SharedPostgreSQL addon is loaded by the plugin manager.
    """
    owner = next(
        (cls for cls in type(db).__mro__ if "_get_metadata" in vars(cls)), None
    )
    return owner is not None and owner.__name__ in ("DBAPI", "SharedDBAPI")


class _MetadataPrefetch:
    """Answer `_get_metadata` from one query of all of the tree's settings."""

    def __init__(self, db: DbGeneric) -> None:
        self.db = db
        # serialized values by setting, for the serializer's metadata field
        self.rows: dict[str, Any] | None = None
        self.field: str | None = None

    def _fetch(self) -> dict[str, Any]:
        field = self.db.serializer.metadata_field
        if self.rows is None or self.field != field:
            scope_sql, scope_params = metadata_writes.tree_scope(self.db)
            where = f" WHERE 1 = 1{scope_sql}" if scope_sql else ""
            self.db.dbapi.execute(
                f"SELECT setting, {field} FROM metadata{where}", scope_params
            )
            self.rows = {row[0]: row[1] for row in self.db.dbapi.fetchall()}
            self.field = field
        return self.rows

    def get_metadata(self, key, default="_"):
        rows = self._fetch()
        if key in rows:
            # same as DBAPI._get_metadata and SharedDBAPI._get_metadata
            return self.db.serializer.metadata_to_object(rows[key])
        if isinstance(default, str) and default == "_":
            return []
        return default

    def set_metadata(self, key, value, use_txn=True):
        self.rows = None
        return type(self.db)._set_metadata(self.db, key, value, use_txn=use_txn)


# remembering that the schema exists


def _schema_cache_key(directory: str) -> tuple:
    path = os.path.join(directory, "settings.ini")
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        mtime = None
    return (os.path.realpath(directory), mtime)


def _remembering_probe(probe: Callable[..., bool], key: tuple) -> Callable:
    """Wrap a schema probe so that its positive answers are remembered."""

    def remembering(*args):
        entry = key + (probe.__name__,) + args
        if entry in _existing_schema:
            return True
        exists = probe(*args)
        if exists:
            _existing_schema.add(entry)
        return exists

    return remembering


def _initialize_remembering_schema(db: DbGeneric, directory: str) -> Callable:
    """Return an `_initialize` that wraps the new connection's schema probes."""

    def initialize(directory_, username, password):
        type(db)._initialize(db, directory_, username, password)
        key = _schema_cache_key(directory)
        for name in ("table_exists", "column_exists"):
            probe = getattr(db.dbapi, name, None)
            if probe is not None:
                setattr(db.dbapi, name, _remembering_probe(probe, key))

    return initialize


# load


def _deferred(*args, **kwargs):
    return _NOT_LOADED


def _shadow_for_load(db: DbGeneric, directory: str) -> list[str]:
    """Set the instance attributes that change what load() does."""
    shadowed = []

    def shadow(name, value):
        setattr(db, name, value)
        shadowed.append(name)

    shadow("get_gender_stats", _deferred)
    if type(db).get_surname_list is not DbGeneric.get_surname_list:
        # DbGeneric's own reads the list we're about to defer
        shadow("get_surname_list", _deferred)
    if _reads_metadata_like_dbapi(db):
        prefetch = _MetadataPrefetch(db)
        shadow("_get_metadata", prefetch.get_metadata)
        shadow("_set_metadata", prefetch.set_metadata)
    if type(db).__name__ in POSTGRES_BACKENDS and directory != ":memory:":
        shadow("_initialize", _initialize_remembering_schema(db, directory))
    return shadowed


def load(self, directory, *args, **kwargs):
    """Load the database, deferring what most requests don't need."""
    if kwargs.get("force_schema_upgrade"):
        # an upgrade may use any of it; keep load() exactly as it was
        return _patched_load(self, directory, *args, **kwargs)
    shadowed = _shadow_for_load(self, directory)
    try:
        return _patched_load(self, directory, *args, **kwargs)
    finally:
        for name in shadowed:
            self.__dict__.pop(name, None)


def apply_patch() -> None:
    """Make DbGeneric.load() cheap. Apply after metadata_writes."""
    global _patched_load  # pylint: disable=global-statement
    if getattr(DbGeneric, "_webapi_fast_load", False):
        return
    _patched_load = DbGeneric.load
    DbGeneric.load = load
    DbGeneric.genderStats = _lazy_property("genderStats", _load_gender_stats)
    DbGeneric.surname_list = _lazy_property("surname_list", _load_surname_list)
    DbGeneric.webapi_gender_stats_loaded = gender_stats_loaded
    DbGeneric._webapi_fast_load = True
