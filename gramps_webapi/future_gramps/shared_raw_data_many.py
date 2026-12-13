#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026       David Straub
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

"""Read many objects of a SharedPostgreSQL tree in one query.

Older releases of the SharedPostgreSQL addon scope `_get_raw_data` to the
tree but have no `_get_raw_data_many`. `raw_data_many` then falls back to
one query per handle on purpose (an unscoped batch read would see other
trees), so a page of N objects costs N round trips.

This copies the scoped batch read of the addon's maintenance/gramps60
branch. The addon isn't Gramps core, but the module lives here for the same
reason as the core backports: remove it once the pinned addon has it.
"""

from gramps.gen.db.dbconst import KEY_TO_NAME_MAP

from .raw_data_many import RAW_DATA_BATCH_SIZE


def shared_get_raw_data_many(self, obj_key, handles):
    """
    Yield (handle, raw data) for the objects of this tree with the given
    handles, leaving out handles that are not found. Reads up to
    RAW_DATA_BATCH_SIZE objects per query.
    """
    table = KEY_TO_NAME_MAP[obj_key]
    handles = list(dict.fromkeys(handles))
    for start in range(0, len(handles), RAW_DATA_BATCH_SIZE):
        batch = handles[start : start + RAW_DATA_BATCH_SIZE]
        marks = ", ".join("?" * len(batch))
        self.dbapi.execute(
            f"SELECT handle, {self.serializer.data_field} FROM {table} "
            f"WHERE handle IN ({marks}) AND treeid = ?",
            [*batch, self.dbapi.treeid],
        )
        # all rows are fetched before yielding, so callers may query
        # the database in between
        for handle, data in self.dbapi.fetchall():
            yield handle, self.serializer.string_to_data(data)


def apply_patch(db_class: type) -> None:
    """Give a SharedPostgreSQL database class a scoped batch read.

    Only if the addon doesn't define one itself; checked on the class, not
    inherited, because the inherited DBAPI one would read unscoped.
    """
    if "_get_raw_data_many" not in vars(db_class):
        # setattr: the hook is added to a class the type checker sees without it
        setattr(db_class, "_get_raw_data_many", shared_get_raw_data_many)
