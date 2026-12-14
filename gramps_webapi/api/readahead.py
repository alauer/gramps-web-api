#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026      Gramps Web API contributors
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

"""Read objects in batches while an exporter walks a whole tree.

Gramps' exporters read every object with its own query. The XML exporter
walks each class as ``for handle in sorted(db.get_X_handles()):
db.get_X_from_handle(handle)``; the GEDCOM and CSV exporters walk some
classes in the order the database lists the handles. On SQLite a query is a
function call; on a networked PostgreSQL server it is a round trip, and a
full export of a large tree makes about three quarters of a million.

While installed, reads that walk a class in one of these two orders are
served from a window of the next `RAW_DATA_BATCH_SIZE` objects of the walk,
read with one batch query. Any other read (a reference followed out of
order, a repeated read) falls through to the backend's own one-row read.

Only use it on a snapshot (`snapshot.consistent_read`): the handle lists and
the batches must come from the same state of the tree, or a window could
serve an object that changed after it was read.

It pays off only for exporters that mostly walk: the reads of one that
mostly follows references sometimes look like a walk for two steps, and
each such false start reads a window it hardly uses (see
`export.READAHEAD_EXTENSIONS`).
"""

from __future__ import annotations

import bisect
import logging
from array import array
from contextlib import contextmanager
from typing import Any, Callable, Generator, Optional

from gramps.gen.db.generic import DbGeneric
from gramps.plugins.db.dbapi.dbapi import DBAPI

from ..future_gramps.raw_data_many import RAW_DATA_BATCH_SIZE, dbapi_get_raw_data_many

LOG = logging.getLogger(__name__)

RawRead = Callable[[int, str], Any]
Position = Callable[[str], Optional[int]]


class _Walk:
    """An order in which an exporter may read all objects of a class.

    A walk reads ahead once two reads in a row each moved forward by at
    most a window. A sequential reader gets there after two reads, and
    through a `RestrictedDb`, which skips the objects it may not see, gaps
    narrower than a window don't break the walk. A random reader rarely
    moves forward twice in a row by so little, so it rarely costs a batch.
    """

    def __init__(self, handles: list[str], position: Position, size: int) -> None:
        self.handles = handles
        self.position = position
        self.size = size
        # handle -> (position, raw data)
        self.window: dict[str, tuple[int, Any]] = {}
        self._last: Optional[int] = None
        self._moving_forward = False

    def _step(self, position: int) -> bool:
        """Record a read at `position`; return whether the walk is sequential."""
        was_forward = self._moving_forward
        last = self._last
        self._moving_forward = last is not None and last < position <= last + self.size
        self._last = position
        return was_forward and self._moving_forward

    def take(self, handle: str) -> Any:
        """Hand out an object of the window, once, and record the read.

        Gramps keeps the object it builds inside the raw data, and callers
        may change that object, so the same raw data must not be served twice.
        """
        position, data = self.window.pop(handle)
        self._step(position)
        return data

    def take_recorded(self, handle: str) -> Any:
        """Hand out an object of the window whose read is recorded already."""
        return self.window.pop(handle)[1]

    def wants_window_at(self, handle: str, first_of_class: bool) -> Optional[int]:
        """Record a read outside the window; return where to read the next
        window if the read starts or continues a sequential walk."""
        position = self.position(handle)
        if position is None:
            return None
        # the first read of a class, at its start, reads ahead at once, so
        # that classes of only a few objects are read in one query too
        starts_walk = first_of_class and position == 0
        sequential = self._step(position)
        return position if starts_walk or sequential else None

    def fill(self, start: int, rows: dict[str, Any]) -> None:
        """Replace the window with the rows read for the batch at `start`.

        What is left of the last window is dropped: objects the walk
        skipped are read one by one if they are needed after all.
        """
        batch = self.handles[start : start + self.size]
        self.window = {
            handle: (index, rows[handle])
            for index, handle in enumerate(batch, start)
            if handle in rows
        }


class Readahead:
    """Serve whole-class walks over a database handle from batch reads."""

    def __init__(
        self, db: Any, single_read: RawRead, batch_size: int = RAW_DATA_BATCH_SIZE
    ) -> None:
        self._db = db
        self._single_read = single_read
        self._batch_size = batch_size
        self._walks: dict[int, tuple[_Walk, ...]] = {}
        self.batches = 0
        self.window_reads = 0
        self.single_reads = 0

    def read(self, obj_key: int, handle: str) -> Any:
        """Return the raw data of an object, like `_get_raw_data`."""
        first_of_class = obj_key not in self._walks
        walks = self._class_walks(obj_key)
        for walk in walks:
            if handle in walk.window:
                self.window_reads += 1
                return walk.take(handle)
        # the first walk that continues gets the batch: asking the other one
        # too would make it see a random read
        for walk in walks:
            start = walk.wants_window_at(handle, first_of_class)
            if start is None:
                continue
            self._fill(obj_key, walk, start)
            if handle in walk.window:
                self.window_reads += 1
                return walk.take_recorded(handle)
            break
        self.single_reads += 1
        return self._single_read(obj_key, handle)

    def _fill(self, obj_key: int, walk: _Walk, start: int) -> None:
        batch = walk.handles[start : start + self._batch_size]
        walk.fill(start, dict(self._db._get_raw_data_many(obj_key, batch)))
        self.batches += 1

    def _class_walks(self, obj_key: int) -> tuple[_Walk, ...]:
        walks = self._walks.get(obj_key)
        if walks is None:
            walks = self._make_walks(list(self._db._iter_handles(obj_key)))
            self._walks[obj_key] = walks
        return walks

    def _make_walks(self, listed: list[str]) -> tuple[_Walk, ...]:
        """Return the walk in sorted order and the one in database order.

        Both find a handle by bisecting the sorted list; the walk in
        database order maps it back with an array of positions, a fraction
        of the memory of a dict over every handle of a class.
        """
        order = sorted(range(len(listed)), key=listed.__getitem__)
        sorted_handles = [listed[index] for index in order]
        listed_positions = array("I", order)
        del order

        def sorted_position(handle: str) -> Optional[int]:
            index = bisect.bisect_left(sorted_handles, handle)
            if index < len(sorted_handles) and sorted_handles[index] == handle:
                return index
            return None

        def listed_position(handle: str) -> Optional[int]:
            index = sorted_position(handle)
            return None if index is None else listed_positions[index]

        size = self._batch_size
        return (
            _Walk(sorted_handles, sorted_position, size),
            _Walk(listed, listed_position, size),
        )


def reads_in_batches(db: Any) -> bool:
    """Whether the backend's `_get_raw_data_many` reads a batch per query.

    The generic one reads one handle at a time through `_get_raw_data`, so
    a readahead on top of it would only add work.
    """
    db_class = type(db)
    batch_read = getattr(db_class, "_get_raw_data_many", None)
    if batch_read is None or not hasattr(db_class, "_iter_handles"):
        return False
    if batch_read is getattr(DbGeneric, "_get_raw_data_many", None):
        return False
    if batch_read is dbapi_get_raw_data_many:
        # falls back to the generic read for subclasses that scope reads
        return db_class._get_raw_data is DBAPI._get_raw_data
    return True


_NOT_SET = object()


@contextmanager
def readahead(db: Any) -> Generator[Optional[Readahead], None, None]:
    """Serve whole-class walks over `db` from batch reads.

    `db` must be a base database (not a proxy) holding a snapshot. Yields
    None and changes nothing if the backend can't read in batches.
    """
    if not reads_in_batches(db):
        yield None
        return
    # an instance attribute may be there already, e.g. the request read cache
    previous = vars(db).get("_get_raw_data", _NOT_SET)
    reader = Readahead(db, db._get_raw_data)
    db._get_raw_data = reader.read
    try:
        yield reader
    finally:
        if previous is _NOT_SET:
            del db._get_raw_data
        else:
            db._get_raw_data = previous
        LOG.info(
            "Export readahead: %d batches, %d reads from batches, %d single reads",
            reader.batches,
            reader.window_reads,
            reader.single_reads,
        )
