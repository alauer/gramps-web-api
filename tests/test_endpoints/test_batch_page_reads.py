#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026       David Straub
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

"""Pages of list endpoints are read a batch of objects per query."""

import unittest
from unittest.mock import patch

from gramps_webapi.api.resources import base
from gramps_webapi.api.resources.base import (
    GrampsObjectResourceHelper,
    _page_length,
    is_large_share,
)
from gramps_webapi.auth.const import ROLE_GUEST, ROLE_OWNER
from gramps_webapi.future_gramps import shared_raw_data_many

from . import BASE_URL, get_test_client
from .util import fetch_header

ENDPOINTS = [
    "people",
    "families",
    "events",
    "places",
    "citations",
    "sources",
    "repositories",
    "media",
    "notes",
    "tags",
]


def _handles(response) -> list[str]:
    return [obj["handle"] for obj in response.json]


class TestBatchPageReads(unittest.TestCase):
    """Paged lists read in batches, in page order, without hidden objects."""

    @classmethod
    def setUpClass(cls):
        cls.client = get_test_client()

    def _get(self, url, header):
        rv = self.client.get(url, headers=header)
        self.assertEqual(rv.status_code, 200, url)
        return rv

    def test_page_reads_no_object_one_by_one(self):
        """A page is read without a `get_<class>_from_handle` per object."""
        for role in [ROLE_OWNER, ROLE_GUEST]:
            header = fetch_header(self.client, role=role)
            for endpoint in ENDPOINTS:
                with self.subTest(role=role, endpoint=endpoint):
                    with patch.object(
                        GrampsObjectResourceHelper,
                        "get_object_from_handle",
                        side_effect=AssertionError("read one by one"),
                    ):
                        rv = self._get(
                            f"{BASE_URL}/{endpoint}/?keys=handle&page=1"
                            "&pagesize=20&sort=-change",
                            header,
                        )
                    self.assertGreater(len(rv.json), 0)

    def test_page_order_is_handle_order_of_the_sort(self):
        """Batched pages keep the order of the sorted list, for every class."""
        for role in [ROLE_OWNER, ROLE_GUEST]:
            header = fetch_header(self.client, role=role)
            for endpoint in ENDPOINTS:
                sorts = ["-change"] if endpoint == "tags" else ["gramps_id", "-change"]
                for sort in sorts:
                    with self.subTest(role=role, endpoint=endpoint, sort=sort):
                        url = f"{BASE_URL}/{endpoint}/?keys=handle&sort={sort}"
                        expected = _handles(self._get(url, header))
                        pages = []
                        for page in range(1, len(expected) // 7 + 2):
                            pages += _handles(
                                self._get(f"{url}&page={page}&pagesize=7", header)
                            )
                        self.assertEqual(pages, expected)

    def test_page_for_guest_leaves_out_private_objects(self):
        """A guest's batched pages equal those read one object at a time."""
        guest = fetch_header(self.client, role=ROLE_GUEST)
        for endpoint in ENDPOINTS:
            with self.subTest(endpoint=endpoint):
                url = f"{BASE_URL}/{endpoint}/?page=1&pagesize=100000&sort=-change"
                batched = self._get(url, guest).json
                with patch.object(
                    GrampsObjectResourceHelper,
                    "get_objects_from_handles",
                    GrampsObjectResourceHelper._get_objects_one_by_one,
                ):
                    one_by_one = self._get(url + "&strip=false", guest).json
                self.assertEqual(batched, one_by_one)

    def test_filtered_list_reads_no_object_one_by_one(self):
        """A filtered list is read in batches and equals the one-by-one read."""
        header = fetch_header(self.client, role=ROLE_OWNER)
        url = (
            f"{BASE_URL}/people/?keys=handle,gramps_id"
            '&rules={"rules":[{"name":"IsFemale"}]}'
        )
        with patch.object(
            GrampsObjectResourceHelper,
            "get_object_from_handle",
            side_effect=AssertionError("read one by one"),
        ):
            batched = self._get(url, header).json
        with patch.object(
            GrampsObjectResourceHelper,
            "get_objects_from_handles",
            GrampsObjectResourceHelper._get_objects_one_by_one,
        ):
            one_by_one = self._get(url + "&strip=false", header).json
        self.assertGreater(len(batched), 0)
        self.assertEqual(batched, one_by_one)


class TestLargePageReads(unittest.TestCase):
    """Pages holding much of a table are scanned, or sorted as objects."""

    @classmethod
    def setUpClass(cls):
        cls.client = get_test_client()

    def _handles(self, url, header):
        rv = self.client.get(url, headers=header)
        self.assertEqual(rv.status_code, 200, url)
        return _handles(rv)

    def _total(self, endpoint, header):
        rv = self.client.get(f"{BASE_URL}/{endpoint}/?keys=handle", headers=header)
        return len(rv.json)

    def test_large_page_is_scanned_and_small_page_read_by_handle(self):
        for role in [ROLE_OWNER, ROLE_GUEST]:
            header = fetch_header(self.client, role=role)
            for endpoint in ENDPOINTS:
                total = self._total(endpoint, header)
                for pagesize, scanned in [(1, total <= 2), (total, True)]:
                    with self.subTest(role=role, endpoint=endpoint, pagesize=pagesize):
                        # GIVEN a page of 1 object or of the whole table
                        url = (
                            f"{BASE_URL}/{endpoint}/?keys=handle,change"
                            f"&page=1&pagesize={pagesize}&sort=-change"
                        )
                        # WHEN it is requested
                        with patch.object(
                            base, "_scan_raw_data", wraps=base._scan_raw_data
                        ) as scan:
                            self._handles(url, header)
                        # THEN only the large page is read by scanning
                        self.assertEqual(scan.called, scanned)

    def test_large_page_scan_equals_read_by_handle(self):
        """Scanned pages keep page order and leave out what a guest can't see."""
        for role in [ROLE_OWNER, ROLE_GUEST]:
            header = fetch_header(self.client, role=role)
            for endpoint in ENDPOINTS:
                total = self._total(endpoint, header)
                sorts = ["-change"] if endpoint == "tags" else ["gramps_id", "-change"]
                for sort in sorts:
                    with self.subTest(role=role, endpoint=endpoint, sort=sort):
                        # GIVEN a page of 60 % of the table, past the scan share
                        pagesize = max(int(total * 0.6), 1)
                        url = (
                            f"{BASE_URL}/{endpoint}/?keys=handle,private&page=1"
                            f"&pagesize={pagesize}&sort={sort}"
                        )
                        # WHEN it is read by scanning and, with the scan
                        # disabled, by handle
                        scanned = self._handles(url, header)
                        with patch.object(base, "SCAN_PAGE_SHARE", 2.0):
                            by_handle = self._handles(url + "&strip=false", header)
                        # THEN both are the same page of the full sorted list
                        full = self._handles(
                            f"{BASE_URL}/{endpoint}/?keys=handle&sort={sort}", header
                        )
                        self.assertEqual(scanned, full[:pagesize])
                        self.assertEqual(scanned, by_handle)

    def test_large_page_without_sql_sort_is_sorted_as_objects(self):
        """Without a SQL sort, a near-whole-table page skips the raw sort."""
        for role in [ROLE_OWNER, ROLE_GUEST]:
            header = fetch_header(self.client, role=role)
            total = self._total("people", header)
            full = self._handles(
                f"{BASE_URL}/people/?keys=handle&sort=-change,gramps_id", header
            )
            for pagesize, raw_sorted in [(total // 2, True), (total, False)]:
                with self.subTest(role=role, pagesize=pagesize):
                    # GIVEN the SQL sort is unavailable
                    url = (
                        f"{BASE_URL}/people/?keys=handle,gramps_id&page=1"
                        f"&pagesize={pagesize}&sort=-change,gramps_id"
                    )
                    with patch.object(
                        base, "page_handles_in_sql", return_value=None
                    ), patch.object(
                        base,
                        "sort_handles_by_raw_data",
                        wraps=base.sort_handles_by_raw_data,
                    ) as raw_sort:
                        # WHEN half or all of the table is requested as a page
                        page = self._handles(url, header)
                    # THEN only the half page is sorted by raw data, and both
                    # are slices of the full sorted list
                    self.assertEqual(raw_sort.called, raw_sorted)
                    self.assertEqual(page, full[:pagesize])

    def test_filtered_list_matching_most_objects_is_scanned(self):
        header = fetch_header(self.client, role=ROLE_GUEST)
        # GIVEN a filter that matches every person
        url = (
            f"{BASE_URL}/people/?keys=handle,gramps_id"
            '&rules={"rules":[{"name":"Everyone"}]}'
        )
        # WHEN the filtered list is requested
        with patch.object(base, "_scan_raw_data", wraps=base._scan_raw_data) as scan:
            scanned = self._handles(url, header)
        # THEN it is scanned, and equals the list read by handle
        self.assertTrue(scan.called)
        with patch.object(base, "SCAN_PAGE_SHARE", 2.0):
            by_handle = self._handles(url + "&strip=false", header)
        self.assertEqual(scanned, by_handle)


class TestLargeShare(unittest.TestCase):
    """Which pages count as a large share of their table."""

    def test_is_large_share_at_and_above_share_is_true(self):
        self.assertTrue(is_large_share(50, 100, 0.5))
        self.assertTrue(is_large_share(100, 100, 0.5))

    def test_is_large_share_below_share_is_false(self):
        self.assertFalse(is_large_share(49, 100, 0.5))

    def test_is_large_share_with_unknown_total_is_false(self):
        self.assertFalse(is_large_share(0, 0, 0.5))
        self.assertFalse(is_large_share(10, 0, 0.5))

    def test_page_length_of_last_and_past_the_end_page(self):
        self.assertEqual(_page_length(total=10, offset=0, pagesize=4), 4)
        self.assertEqual(_page_length(total=10, offset=8, pagesize=4), 2)
        self.assertEqual(_page_length(total=10, offset=12, pagesize=4), 0)


class _DbWithoutBatchRead:
    def _get_raw_data(self, obj_key, handle):
        return None


class _DbWithBatchRead(_DbWithoutBatchRead):
    def _get_raw_data_many(self, obj_key, handles):
        return iter(())


class TestSharedRawDataManyPatch(unittest.TestCase):
    """The SharedPostgreSQL patch only fills in a missing batch read."""

    def test_apply_patch_without_own_batch_read_adds_scoped_one(self):
        # GIVEN a database class that reads one object, scoped, but not many
        db_class = type("OldShared", (_DbWithoutBatchRead,), {})

        # WHEN the patch is applied
        shared_raw_data_many.apply_patch(db_class)

        # THEN it reads many with the scoped batch read
        self.assertIs(
            vars(db_class)["_get_raw_data_many"],
            shared_raw_data_many.shared_get_raw_data_many,
        )

    def test_apply_patch_with_own_batch_read_keeps_it(self):
        # GIVEN a database class that defines its own batch read
        db_class = type("NewShared", (_DbWithBatchRead,), {})
        db_class._get_raw_data_many = _DbWithBatchRead._get_raw_data_many
        own = vars(db_class)["_get_raw_data_many"]

        # WHEN the patch is applied
        shared_raw_data_many.apply_patch(db_class)

        # THEN its own batch read is kept
        self.assertIs(vars(db_class)["_get_raw_data_many"], own)
