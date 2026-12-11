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

from gramps_webapi.api.resources.base import GrampsObjectResourceHelper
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
        owner = fetch_header(self.client, role=ROLE_OWNER)
        hidden_somewhere = False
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
                owner_count = len(self._get(url, owner).json)
                hidden_somewhere |= len(batched) < owner_count
        # the example tree has private objects, so this compared something
        self.assertTrue(hidden_somewhere)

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
