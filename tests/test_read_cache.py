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

"""Tests for gramps_webapi.api.read_cache."""

import unittest

from gramps.gen.db import DbTxn
from gramps.gen.db.dbconst import PERSON_KEY
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person

from gramps_webapi.api import read_cache


def _db_with_person():
    db = make_database("sqlite")
    db.load(":memory:")
    person = Person()
    person.set_handle("P1")
    person.set_gramps_id("I1")
    person.primary_name.set_first_name("Anna")
    with DbTxn("seed", db) as trans:
        db.add_person(person, trans)
    return db


class _CountingReads:
    """Count the reads that reach the backend's `_get_raw_data`."""

    def __init__(self, db):
        self.count = 0
        original = db._get_raw_data

        def counting(obj_key, handle):
            self.count += 1
            return original(obj_key, handle)

        db._get_raw_data = counting


class ReadCacheTest(unittest.TestCase):
    def setUp(self):
        self.db = _db_with_person()
        self.reads = _CountingReads(self.db)
        self.cache = read_cache.install(self.db)

    def tearDown(self):
        self.db.close()

    def test_getPerson_readTwice_shouldQueryTheDatabaseOnce(self):
        # GIVEN a handle with a read cache
        # WHEN the same person is read twice, as object and as raw data
        first = self.db.get_person_from_handle("P1")
        second = self.db.get_raw_person_data("P1")

        # THEN the backend is read once, and both are the same person
        self.assertEqual(self.reads.count, 1)
        self.assertEqual(first.gramps_id, second["gramps_id"])
        self.assertEqual((self.cache.hits, self.cache.misses), (1, 1))

    def test_getPerson_afterCallerChangedTheObject_shouldReturnStoredData(self):
        # GIVEN a person read once and changed in memory by the caller
        person = self.db.get_person_from_handle("P1")
        person.primary_name.set_first_name("Changed")
        raw = self.db.get_raw_person_data("P1")
        raw["gramps_id"] = "CHANGED"

        # WHEN it is read again
        again = self.db.get_person_from_handle("P1")

        # THEN it is as stored, without the caller's changes
        self.assertEqual(again.primary_name.first_name, "Anna")
        self.assertEqual(again.gramps_id, "I1")

    def test_getRawData_ofMissingHandle_shouldBeRememberedAsMissing(self):
        # GIVEN a handle that doesn't exist
        # WHEN it is read twice
        first = self.db._get_raw_data(PERSON_KEY, "NOPE")
        second = self.db._get_raw_data(PERSON_KEY, "NOPE")

        # THEN both reads give None, from a single backend read
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(self.reads.count, 1)

    def test_disable_afterReads_shouldReadTheDatabaseAgain(self):
        # GIVEN a person in the cache
        self.db.get_raw_person_data("P1")

        # WHEN the cache is disabled, as when the request opens a write handle
        read_cache.disable(self.db)
        self.db.get_raw_person_data("P1")

        # THEN the next read goes to the database
        self.assertEqual(self.reads.count, 2)

    def test_read_beyondTheLimit_shouldStopCachingButStillAnswer(self):
        # GIVEN a cache that may keep one object
        self.cache.max_objects = 1
        self.db._get_raw_data(PERSON_KEY, "NOPE")

        # WHEN another object is read twice
        self.db.get_raw_person_data("P1")
        data = self.db.get_raw_person_data("P1")

        # THEN it is read from the database both times, and answered
        self.assertEqual(self.reads.count, 3)
        self.assertEqual(data["gramps_id"], "I1")

    def test_install_onBackendWithoutDbapi_shouldReturnNone(self):
        # GIVEN an object that is no DB-API backend
        class NoBackend:
            def _get_raw_data(self, obj_key, handle):
                return None

        # WHEN a cache is installed
        # THEN there is none
        self.assertIsNone(read_cache.install(NoBackend()))


if __name__ == "__main__":
    unittest.main()
