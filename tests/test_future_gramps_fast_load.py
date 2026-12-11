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

"""Tests for gramps_webapi.future_gramps.fast_load."""

import sys
import tempfile
import unittest
from unittest.mock import patch

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Person, Surname

from gramps_webapi.future_gramps import fast_load, metadata_writes


def setUpModule():
    metadata_writes.apply_patch()
    fast_load.apply_patch()


def _person(handle: str, first_name: str, surname: str, gender: int) -> Person:
    person = Person()
    person.set_handle(handle)
    person.set_gramps_id(handle)
    person.set_gender(gender)
    person.primary_name.set_first_name(first_name)
    name = Surname()
    name.set_surname(surname)
    person.primary_name.add_surname(name)
    return person


class _StatementLog:
    """Collect the SQL a SQLite connection runs, from the moment it opens."""

    def __init__(self):
        self.statements: list[str] = []

    def __enter__(self):
        # the plugin manager loads the SQLite backend as its own module, so
        # patch the Connection class of the module that backend came from
        backend_module = sys.modules[type(make_database("sqlite")).__module__]
        connection_class = backend_module.Connection
        original = connection_class.execute
        log = self.statements

        def execute(conn, sql, *args, **kwargs):
            log.append(sql)
            return original(conn, sql, *args, **kwargs)

        self._patch = patch.object(connection_class, "execute", execute)
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()

    def matching(self, text: str) -> list[str]:
        return [sql for sql in self.statements if text in sql]


class FastLoadTest(unittest.TestCase):
    """Opening a tree defers what most requests don't use."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name
        db = self._open()
        with DbTxn("seed", db) as trans:
            db.add_person(_person("P1", "Anna", "Zed", Person.FEMALE), trans)
            db.add_person(_person("P2", "Bert", "Alpha", Person.MALE), trans)
            db.add_person(_person("P3", "Anna", "Alpha", Person.FEMALE), trans)
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _open(self):
        db = make_database("sqlite")
        db.load(self.path)
        return db

    def test_load_withDefaults_shouldNotReadSurnamesOrGenderStats(self):
        # GIVEN an existing tree
        # WHEN it is opened
        with _StatementLog() as log:
            db = self._open()
        try:
            # THEN neither the surnames nor the gender statistics are read
            self.assertEqual(log.matching("DISTINCT surname"), [])
            self.assertEqual(log.matching("FROM gender_stats"), [])
            # AND all metadata settings are read with a single query
            self.assertEqual(len(log.matching("FROM metadata")), 1)
        finally:
            db.close(update=False)

    def test_genderStats_onFirstUse_shouldHoldTheStoredCounts(self):
        # GIVEN an opened tree whose gender statistics weren't read yet
        db = self._open()
        try:
            # WHEN they are used
            stats = db.genderStats

            # THEN they hold what was stored: (male, female, unknown)
            self.assertEqual(stats.name_stats("Anna"), (0, 2, 0))
            self.assertEqual(stats.name_stats("Bert"), (1, 0, 0))
            self.assertEqual(stats.guess_gender("Anna"), Person.FEMALE)
        finally:
            db.close(update=False)

    def test_surnameList_onFirstUse_shouldHoldTheSortedSurnames(self):
        # GIVEN an opened tree
        db = self._open()
        try:
            # WHEN its surname list is used directly and via the method
            # THEN both give the same sorted, distinct surnames
            self.assertEqual(db.surname_list, ["Alpha", "Zed"])
            self.assertEqual(db.get_surname_list(), ["Alpha", "Zed"])
        finally:
            db.close(update=False)

    def test_metadata_afterLoad_shouldMatchWhatWasStored(self):
        # GIVEN a tree with a custom event type and a stored person index
        db = self._open()
        db.event_names.add("Lab event")
        db.close()

        # WHEN it is opened again
        db = self._open()
        try:
            # THEN the settings read with one query are the stored ones
            self.assertIn("Lab event", db.event_names)
            self.assertEqual(db.pmap_index, 0)
            self.assertEqual(db.get_schema_version(), db.VERSION[0])
            # AND settings read after load() still come from the database
            self.assertIsNone(db.get_default_handle())
        finally:
            db.close(update=False)

    def test_addPerson_afterLazyLoad_shouldStoreCorrectGenderStats(self):
        # GIVEN an opened tree, whose gender statistics weren't read yet
        db = self._open()
        # WHEN a person is added (which reads them) and the tree is closed
        with DbTxn("add", db) as trans:
            db.add_person(_person("P4", "Anna", "Zed", Person.UNKNOWN), trans)
        db.close()

        # THEN reopening gives the old counts plus the new person
        db = self._open()
        try:
            self.assertEqual(db.genderStats.name_stats("Anna"), (0, 2, 1))
            self.assertEqual(db.genderStats.name_stats("Bert"), (1, 0, 0))
        finally:
            db.close(update=False)

    def test_close_afterCommitWithoutPersonChange_shouldNotReadGenderStats(self):
        # GIVEN an opened tree, with a commit that doesn't touch people
        db = self._open()
        db.event_names.add("Another event")

        # WHEN it is closed
        with _StatementLog() as log:
            db.close()

        # THEN the gender statistics are neither read nor written
        self.assertEqual(log.matching("gender_stats"), [])

    def test_load_withSchemaUpgrade_shouldUseTheUnpatchedLoad(self):
        # GIVEN an existing tree
        db = make_database("sqlite")

        # WHEN it is loaded for a schema upgrade
        with _StatementLog() as log:
            db.load(self.path, force_schema_upgrade=True)
        try:
            # THEN load() reads everything as Gramps does
            self.assertEqual(len(log.matching("DISTINCT surname")), 1)
            self.assertEqual(len(log.matching("FROM gender_stats")), 1)
        finally:
            db.close(update=False)

    def test_newTree_onFirstLoad_shouldBeCreatedAndReadable(self):
        # GIVEN an empty directory
        with tempfile.TemporaryDirectory() as path:
            # WHEN a new tree is created there and reopened
            db = make_database("sqlite")
            db.load(path)
            db.close()
            db = make_database("sqlite")
            db.load(path)
            try:
                # THEN it has the current schema and no people
                self.assertEqual(db.get_schema_version(), db.VERSION[0])
                self.assertEqual(db.surname_list, [])
                self.assertEqual(db.genderStats.stats, {})
            finally:
                db.close(update=False)


if __name__ == "__main__":
    unittest.main()
