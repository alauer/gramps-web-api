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

"""Tests for reading ahead in batches during exports."""

import gzip
import os
import random
import re
import tempfile
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from gramps.gen.db.dbconst import PERSON_KEY
from gramps.gen.db.utils import open_database
from gramps.gen.user import User
from gramps.plugins.db.dbapi.dbapi import DBAPI

from gramps_webapi.api import export
from gramps_webapi.api.access import AccessPolicy, RestrictedDb
from gramps_webapi.api.export import ExportOptions
from gramps_webapi.api.readahead import Readahead, readahead, reads_in_batches
from gramps_webapi.future_gramps import raw_data_many
from tests import ExampleDbSQLite
from tests.test_privacy_canary import _plant

TREE_NAME = "readahead"
BATCH = 4


class FakeDb:
    """A backend whose reads are counted: one-row reads and batch reads."""

    def __init__(self, handles):
        self.listed = list(handles)
        self.rows = {handle: {"handle": handle} for handle in self.listed}
        self.single_reads = []
        self.batch_reads = []

    def _iter_handles(self, obj_key):
        return iter(self.listed)

    def _get_raw_data(self, obj_key, handle):
        self.single_reads.append(handle)
        return self.rows.get(handle)

    def _get_raw_data_many(self, obj_key, handles):
        self.batch_reads.append(list(handles))
        return (
            (handle, self.rows[handle]) for handle in handles if handle in self.rows
        )


def _reader(db, batch_size=BATCH):
    return Readahead(db, db._get_raw_data, batch_size=batch_size)


def _handles(count):
    # zero-padded, so sorted order is the numeric order
    return [f"H{index:04d}" for index in range(count)]


# --- the walk logic, on a fake backend ---


def test_read_sorted_walk_reads_one_batch_per_window():
    # GIVEN 10 objects listed in an order that is not sorted:
    handles = _handles(10)
    db = FakeDb(reversed(handles))
    reader = _reader(db)

    # WHEN they are read in sorted order, like the XML exporter does,
    results = [reader.read(PERSON_KEY, handle) for handle in handles]

    # THEN every object comes back, from 3 batches and no one-row reads:
    assert [row["handle"] for row in results] == handles
    assert db.batch_reads == [handles[0:4], handles[4:8], handles[8:10]]
    assert db.single_reads == []


def test_read_walk_in_database_order_reads_in_batches():
    # GIVEN objects listed in an unsorted order:
    handles = _handles(9)
    listed = handles[5:] + handles[:5]
    db = FakeDb(listed)
    reader = _reader(db)

    # WHEN they are read in the order the database lists them (GEDCOM, CSV),
    results = [reader.read(PERSON_KEY, handle)["handle"] for handle in listed]

    # THEN they are served from batches in that order:
    assert results == listed
    assert db.batch_reads == [listed[0:4], listed[4:8], listed[8:9]]
    assert db.single_reads == []


def test_read_with_gaps_keeps_reading_ahead():
    # GIVEN a walk that skips every third object, like a RestrictedDb
    # skipping private ones:
    handles = _handles(30)
    db = FakeDb(handles)
    reader = _reader(db)
    visible = [handle for index, handle in enumerate(handles) if index % 3]

    # WHEN the visible objects are read in order,
    for handle in visible:
        reader.read(PERSON_KEY, handle)

    # THEN the first two reads are one-row reads, and all others come from
    # batches:
    assert db.single_reads == visible[:2]
    assert reader.window_reads == len(visible) - 2


def test_read_resumes_after_a_gap_wider_than_a_window():
    # GIVEN a walk with a gap of 10 objects, more than a window:
    handles = _handles(40)
    db = FakeDb(handles)
    reader = _reader(db)
    walked = handles[:10] + handles[20:]

    # WHEN it is read,
    for handle in walked:
        reader.read(PERSON_KEY, handle)

    # THEN only the two reads after the gap are one-row reads:
    assert db.single_reads == handles[20:22]
    assert reader.window_reads == len(walked) - 2


def test_read_random_access_falls_through_without_batches():
    # GIVEN a large class read in random order, like references followed
    # by the GEDCOM exporter:
    handles = _handles(2000)
    db = FakeDb(handles)
    reader = _reader(db, batch_size=50)
    sample = random.Random(4).sample(handles[1:], 200)

    # WHEN the objects are read,
    results = [reader.read(PERSON_KEY, handle)["handle"] for handle in sample]

    # THEN they come back right, nearly all with one-row reads:
    assert results == sample
    assert len(db.batch_reads) <= 5
    assert len(db.single_reads) >= 190


def test_read_same_object_twice_gives_fresh_raw_data():
    # GIVEN an object served from a window:
    db = FakeDb(_handles(3))
    reader = _reader(db)
    first = reader.read(PERSON_KEY, "H0000")

    # WHEN it is read again,
    second = reader.read(PERSON_KEY, "H0000")

    # THEN the second read comes from the database, not the window, which
    # handed the object out already:
    assert first == second
    assert db.single_reads == ["H0000"]


def test_read_finished_walk_can_start_over():
    # GIVEN a class that was read completely:
    handles = _handles(8)
    db = FakeDb(handles)
    reader = _reader(db)
    for handle in handles:
        reader.read(PERSON_KEY, handle)

    # WHEN it is walked again, like the CSV exporter walks people twice,
    db.single_reads.clear()
    for handle in handles:
        reader.read(PERSON_KEY, handle)

    # THEN the second walk is read in batches too, after two one-row reads
    # that show it is sequential again:
    assert db.single_reads == handles[:2]
    assert db.batch_reads[-2:] == [handles[2:6], handles[6:8]]


def test_read_missing_handle_falls_through():
    # GIVEN a walk in progress:
    db = FakeDb(_handles(6))
    reader = _reader(db)
    reader.read(PERSON_KEY, "H0000")

    # WHEN a handle that doesn't exist is read,
    result = reader.read(PERSON_KEY, "nope")

    # THEN the backend's own read answers it:
    assert result is None
    assert db.single_reads == ["nope"]


def test_read_object_deleted_after_listing_falls_through():
    # GIVEN a listed object that vanished before its batch was read:
    db = FakeDb(_handles(6))
    del db.rows["H0001"]
    reader = _reader(db)

    # WHEN the walk reaches it,
    reader.read(PERSON_KEY, "H0000")
    result = reader.read(PERSON_KEY, "H0001")

    # THEN it is not found, as with a one-row read:
    assert result is None


def test_readahead_restores_the_previous_read():
    # GIVEN a backend handle with an instance-level read, like the request
    # read cache installs:
    db = FakeDb(_handles(3))
    with patch("gramps_webapi.api.readahead.reads_in_batches", return_value=True):
        installed = db._get_raw_data
        db._get_raw_data = installed

        # WHEN a readahead is used and ends,
        with readahead(db) as reader:
            assert reader is not None
            assert db._get_raw_data == reader.read

    # THEN the previous read is back:
    assert db._get_raw_data == installed


def test_readahead_without_batch_reads_changes_nothing():
    # GIVEN a backend without a batch read:
    class OneByOneDb(FakeDb):
        _get_raw_data_many = None

    db = OneByOneDb(_handles(3))

    # WHEN a readahead is asked for,
    with readahead(db) as reader:
        # THEN there is none:
        assert reader is None
        assert "_get_raw_data" not in vars(db)


# --- on the example tree, in SQLite ---


@pytest.fixture(scope="module")
def db():
    """The example tree, with private canary objects to restrict."""
    # the batch reads are added to Gramps when the app is created
    raw_data_many.apply_patch()
    ExampleDbSQLite(name=TREE_NAME)
    database = open_database(TREE_NAME, force_unlock=True)
    _plant(database)
    yield database
    database.close()


def test_reads_in_batches_on_sqlite(db):
    # GIVEN the SQLite backend, whose batch read is one query per batch,
    # WHEN it is checked, THEN a readahead is used:
    assert isinstance(db, DBAPI)
    assert reads_in_batches(db)


def test_readahead_reads_full_class_walk_with_few_queries(db):
    # GIVEN the example tree's people, in sorted order:
    handles = sorted(db.get_person_handles())

    # WHEN they are read through a readahead, counting the statements,
    with readahead(db):
        with patch.object(db.dbapi, "execute", wraps=db.dbapi.execute) as execute:
            for handle in handles:
                db.get_person_from_handle(handle)

    # THEN there is about one statement per 500 people, plus the listing:
    assert execute.call_count <= len(handles) // 500 + 3
    assert "_get_raw_data" not in vars(db)


def _export(db_handle, extension, tmpdir, use_readahead):
    """Export like `run_export`, with or without the readahead."""
    plugin = next(
        p
        for p in export.BasePluginManager.get_instance().get_export_plugins()
        if p.get_extension() == extension
    )
    # the paths differ only by directory, the GEDCOM header names the file
    directory = os.path.join(tmpdir, str(use_readahead))
    os.makedirs(directory)
    path = os.path.join(directory, f"export.{extension}")
    options = ExportOptions()
    context = (
        export._readahead_snapshot(db_handle)
        if use_readahead
        else export.consistent_read(db_handle)
    )
    with context as snapshot_db:
        assert plugin.get_export_function()(snapshot_db, path, User(), options)
    return path


def _normalised(path, extension):
    """Return the export without the parts that depend on the time it ran."""
    if extension == "gramps":
        with gzip.open(path) as f:
            content = f.read().decode()
        return re.sub(r'<created date="[^"]*"', '<created date="X"', content)
    with open(path, encoding="utf-8") as f:
        content = f.read()
    if extension == "ged":
        # the header records when and to which path the file was written
        content = re.sub(
            r"\n1 DATE [^\n]*\n2 TIME [^\n]*", "\n1 DATE X\n2 TIME X", content
        )
        content = re.sub(r"\n1 FILE [^\n]*", "\n1 FILE X", content)
    return content


@pytest.mark.parametrize("restricted", [False, True])
@pytest.mark.parametrize("extension", ["gramps", "ged", "csv"])
def test_export_with_readahead_is_identical(db, extension, restricted):
    # GIVEN the example tree, as a full or a restricted (guest) view:
    db_handle = RestrictedDb(db, AccessPolicy(view_private=False)) if restricted else db

    # WHEN it is exported with and without readahead,
    with tempfile.TemporaryDirectory() as tmpdir:
        stock = _export(db_handle, extension, tmpdir, use_readahead=False)
        batched = _export(db_handle, extension, tmpdir, use_readahead=True)

        # THEN both files are the same:
        assert _normalised(batched, extension) == _normalised(stock, extension)
    assert "_get_raw_data" not in vars(db)


def test_export_with_readahead_needs_few_single_reads(db):
    # GIVEN the example tree, and a way to see the readahead an export uses:
    readers = []
    original = export.readahead

    @contextmanager
    def recording_readahead(snapshot_db):
        with original(snapshot_db) as reader:
            readers.append(reader)
            yield reader

    # WHEN it is exported to XML,
    with tempfile.TemporaryDirectory() as tmpdir:
        with patch.object(export, "readahead", recording_readahead):
            _export(db, "gramps", tmpdir, use_readahead=True)

    # THEN nearly every object came from a batch:
    [reader] = readers
    assert reader is not None
    assert reader.batches > 0
    assert reader.single_reads * 50 < reader.window_reads, vars(reader)


@pytest.mark.parametrize("extension", ["ged", "csv", "vcf", "gw", "wft"])
def test_export_snapshot_for_reference_following_exporter_reads_one_row_at_a_time(
    db, extension
):
    # GIVEN an exporter that mostly follows references, where a readahead
    # reads windows of rows it never serves:
    assert extension not in export.READAHEAD_EXTENSIONS

    # WHEN the snapshot for its export is taken,
    with export._export_snapshot(db, extension) as snapshot_db:
        # THEN the backend's own one-row read is left in place:
        assert "_get_raw_data" not in vars(snapshot_db)


def test_export_snapshot_for_xml_reads_ahead(db):
    # GIVEN the XML exporter, which walks every class in sorted order,
    # WHEN the snapshot for its export is taken,
    with export._export_snapshot(db, "gramps") as snapshot_db:
        # THEN reads go through a readahead:
        assert isinstance(vars(snapshot_db)["_get_raw_data"].__self__, Readahead)
    assert "_get_raw_data" not in vars(db)
