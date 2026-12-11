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

"""Tests for gramps_webapi.future_gramps.metadata_writes."""

import tempfile
import unittest

from gramps.gen.db import DbTxn
from gramps.gen.db.utils import make_database
from gramps.gen.lib import Note, Person, Researcher

from gramps_webapi.future_gramps.metadata_writes import apply_patch


def setUpModule():
    apply_patch()


def _person(handle: str, first_name: str, gender: int) -> Person:
    person = Person()
    person.set_handle(handle)
    person.set_gramps_id(handle)
    person.set_gender(gender)
    person.primary_name.set_first_name(first_name)
    return person


class _Recorder:
    """Record the SQL statements a DB-API connection executes."""

    def __init__(self, dbapi):
        self.statements: list[str] = []
        self._execute = dbapi.execute
        dbapi.execute = self

    def __call__(self, sql, *args, **kwargs):
        self.statements.append(sql)
        return self._execute(sql, *args, **kwargs)

    def writes(self, table: str) -> list[str]:
        return [
            sql
            for sql in self.statements
            if table in sql and sql.split()[0] in ("INSERT", "UPDATE", "DELETE")
        ]


class MetadataWritesTest(unittest.TestCase):
    """Closing the database writes only what changed since it was loaded."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name
        db = self._open()
        with DbTxn("seed", db) as trans:
            for index in range(20):
                gender = Person.MALE if index % 2 else Person.FEMALE
                db.add_person(_person(f"P{index}", f"Name{index}", gender), trans)
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _open(self):
        db = make_database("sqlite")
        db.load(self.path)
        return db

    def _stats_after_reopen(self):
        db = self._open()
        try:
            return dict(db.genderStats.stats)
        finally:
            db.close(update=False)

    def test_close_withoutChanges_shouldWriteNoMetadataAndNoGenderStats(self):
        # GIVEN a database opened for writing without any change
        db = self._open()
        recorder = _Recorder(db.dbapi)

        # WHEN it is closed
        db.close()

        # THEN neither metadata nor gender statistics are written
        self.assertEqual(recorder.writes("metadata"), [])
        self.assertEqual(recorder.writes("gender_stats"), [])

    def test_close_afterNoteCommit_shouldNotRewriteGenderStats(self):
        # GIVEN a database with a committed note, which can't change the
        # gender statistics but does bump has_changed and the note index
        db = self._open()
        with DbTxn("add note", db) as trans:
            db.add_note(Note("a note"), trans)
        recorder = _Recorder(db.dbapi)

        # WHEN it is closed
        db.close()

        # THEN no gender statistics are written, and only the changed
        # settings (here: the note ID index) are
        self.assertEqual(recorder.writes("gender_stats"), [])
        self.assertEqual(len(recorder.writes("metadata")), 1)

    def test_close_afterPersonCommit_shouldWriteOnlyThatName(self):
        # GIVEN a database with one new person whose first name is new
        db = self._open()
        before = dict(db.genderStats.stats)
        with DbTxn("add person", db) as trans:
            db.add_person(_person("NEW", "Fresh", Person.MALE), trans)
        recorder = _Recorder(db.dbapi)

        # WHEN it is closed
        db.close()

        # THEN one DELETE and one INSERT are written for that name only
        self.assertEqual(len(recorder.writes("gender_stats")), 2)
        # AND the reopened statistics equal what a full rewrite would give
        expected = dict(before)
        expected["Fresh"] = (1, 0, 0)
        self.assertEqual(self._stats_after_reopen(), expected)

    def test_close_afterGenderChange_shouldKeepColumnOrderOnReload(self):
        # GIVEN a person whose gender is changed from female to male
        db = self._open()
        person = db.get_person_from_handle("P0")
        person.set_gender(Person.MALE)
        with DbTxn("edit person", db) as trans:
            db.commit_person(person, trans)
        expected = dict(db.genderStats.stats)

        # WHEN the database is closed and reopened
        db.close()

        # THEN the counts read back are exactly the in-memory ones, so the
        # male and female counts haven't swapped
        self.assertEqual(self._stats_after_reopen(), expected)
        self.assertEqual(expected["Name0"], (1, 0, 0))

    def test_close_afterNameRemoved_shouldDeleteItsRow(self):
        # GIVEN a database where a name's last person is removed, and the
        # name is dropped from the in-memory statistics
        db = self._open()
        with DbTxn("remove person", db) as trans:
            db.remove_person_handle("P3", trans)
        del db.genderStats.stats["Name3"]

        # WHEN it is closed and reopened
        db.close()

        # THEN the name is gone from the stored statistics
        self.assertNotIn("Name3", self._stats_after_reopen())

    def test_close_afterMostNamesChanged_shouldRewriteWholeTable(self):
        # GIVEN a database where every name's statistics changed, as after
        # the "rebuild gender statistics" tool
        db = self._open()
        with DbTxn("add note", db) as trans:
            db.add_note(Note("a note"), trans)
        db.genderStats.clear_stats()
        db.genderStats.stats["Only"] = (0, 1, 0)
        recorder = _Recorder(db.dbapi)

        # WHEN it is closed
        db.close()

        # THEN the table is rewritten with one DELETE of all rows
        deletes = [s for s in recorder.writes("gender_stats") if "DELETE" in s]
        self.assertEqual(len(deletes), 1)
        self.assertEqual(self._stats_after_reopen(), {"Only": (0, 1, 0)})

    def test_close_afterResearcherChange_shouldPersistIt(self):
        # GIVEN a database whose researcher changed in memory
        db = self._open()
        researcher = Researcher()
        researcher.set_name("Lab Researcher")
        db.set_researcher(researcher)

        # WHEN it is closed and reopened
        db.close()
        db = self._open()

        # THEN the researcher was saved
        try:
            self.assertEqual(db.get_researcher().get_name(), "Lab Researcher")
        finally:
            db.close(update=False)

    def test_close_afterNewCustomEventType_shouldPersistIt(self):
        # GIVEN a database with a new custom event type in memory
        db = self._open()
        db.event_names.add("Lab custom event")

        # WHEN it is closed and reopened
        db.close()
        db = self._open()

        # THEN the custom type was saved
        try:
            self.assertIn("Lab custom event", db.event_names)
        finally:
            db.close(update=False)

    def test_close_twiceWithoutChanges_shouldNotRepeatTheWrite(self):
        # GIVEN a database whose settings were already saved once by
        # _set_all_metadata() (e.g. close() of a DbGeneric subclass)
        db = self._open()
        db.event_names.add("Once")
        db._set_all_metadata()
        recorder = _Recorder(db.dbapi)

        # WHEN it is closed
        db.close()

        # THEN nothing is written again
        self.assertEqual(recorder.writes("metadata"), [])


if __name__ == "__main__":
    unittest.main()
