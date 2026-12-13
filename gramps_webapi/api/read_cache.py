#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026       Gramps Web API contributors
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
#

"""Remember the objects one request has read, for the rest of the request.

Gramps reads each object with its own query, and building one response
reads the same objects again and again: a full person profile with
`extend=all` on the lab tree reads 625 objects, but only 156 different ones.
On a networked PostgreSQL server every read is a round trip, so the repeats
cost ~0.1 ms each for nothing.

The cache is installed on the request's read-only database handle only, and
keeps the JSON of each object, parsing it again on every hit. Gramps keeps
the object it builds from raw data inside that raw data (`_object`), and
callers may change it, so sharing one parsed copy could leak changes from
one caller to the next.

Writes in the same request use a separate handle. As soon as a request
opens one, the read cache is emptied and switched off, so a read after a
write sees the database, never an earlier copy.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

import orjson
from gramps.gen.lib.json_utils import DataDict

LOG = logging.getLogger(__name__)

# Most objects one request keeps, ~2 kB of JSON each. A request that reads
# more (e.g. a filter walking a large tree) reads the rest from the database.
MAX_CACHED_OBJECTS = 10000

_MISSING = object()


class RawDataCache:
    """The raw data a database handle read, by object type and handle."""

    def __init__(self, max_objects: int = MAX_CACHED_OBJECTS) -> None:
        self._json: dict[tuple[int, str], Optional[bytes]] = {}
        self.max_objects = max_objects
        self.enabled = True
        self.hits = 0
        self.misses = 0

    def read(self, read_raw: Callable[[int, str], Any], obj_key: int, handle: str):
        """Return the raw data of an object, reading it if not known yet."""
        if not self.enabled:
            return read_raw(obj_key, handle)
        key = (obj_key, handle)
        cached = self._json.get(key, _MISSING)
        if cached is not _MISSING:
            self.hits += 1
            if cached is None:
                return None
            assert isinstance(cached, bytes)  # narrows the sentinel-typed .get() for mypy
            return DataDict(orjson.loads(cached))
        self.misses += 1
        data = read_raw(obj_key, handle)
        if len(self._json) < self.max_objects:
            # serialized before anyone can stash an object in it
            self._json[key] = None if data is None else orjson.dumps(data)
        return data

    def disable(self) -> None:
        """Forget everything and stop caching."""
        self.enabled = False
        self._json.clear()


def install(db: Any) -> Optional[RawDataCache]:
    """Make a database handle remember the raw data it reads.

    Only for backends whose single-object reads all go through
    `_get_raw_data`, i.e. the DB-API based ones. Returns None otherwise.
    """
    read_raw = getattr(db, "_get_raw_data", None)
    if read_raw is None or not hasattr(db, "dbapi"):
        return None
    cache = RawDataCache()

    def cached_get_raw_data(obj_key, handle):
        return cache.read(read_raw, obj_key, handle)

    # an instance attribute, so it ends with this handle
    db._get_raw_data = cached_get_raw_data
    db.webapi_raw_data_cache = cache
    return cache


def disable(db: Any) -> None:
    """Switch off the cache of a handle, if it has one."""
    base = getattr(db, "basedb", db)
    cache = getattr(base, "webapi_raw_data_cache", None)
    if cache is not None:
        cache.disable()
