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

"""Tests for `pagesize` without `page` on the object list endpoints."""

import unittest
from unittest.mock import patch

from gramps_webapi.api.resources.sort import page_handles_in_sql
from gramps_webapi.auth.const import ROLE_GUEST

from . import BASE_URL, get_object_count, get_test_client
from .util import fetch_header

# every list endpoint served by GrampsObjectsResource, with its object count key
LIST_ENDPOINTS = {
    "people": "people",
    "families": "families",
    "events": "events",
    "places": "places",
    "citations": "citations",
    "sources": "sources",
    "repositories": "repositories",
    "media": "media",
    "notes": "notes",
}


class TestPagesizeWithoutPage(unittest.TestCase):
    """`pagesize` alone must select the first page, not be ignored."""

    @classmethod
    def setUpClass(cls):
        """Test class setup."""
        cls.client = get_test_client()
        cls.header = fetch_header(cls.client)

    def _get(self, path):
        rv = self.client.get(f"{BASE_URL}/{path}", headers=self.header)
        self.assertEqual(rv.status_code, 200, path)
        return rv

    def test_get_objects_with_pagesize_and_no_page_returns_first_page_and_full_total(
        self,
    ):
        for endpoint, count_key in LIST_ENDPOINTS.items():
            with self.subTest(endpoint=endpoint):
                # GIVEN a list endpoint with more objects than the page size:
                total = get_object_count(count_key)
                self.assertGreater(total, 1)

                # WHEN pagesize=1 is sent without page,
                rv = self._get(f"{endpoint}/?keys=handle&pagesize=1")

                # THEN exactly one object comes back, and X-Total-Count still
                # counts the whole list so clients can page through it:
                self.assertEqual(len(rv.json), 1)
                self.assertEqual(rv.headers["X-Total-Count"], str(total))

    def test_get_people_with_pagesize_and_no_page_matches_explicit_page_one(self):
        # GIVEN the same query once with page=1 and once without page,
        for query in ["keys=handle", "keys=handle,gramps_id&sort=-gramps_id"]:
            with self.subTest(query=query):
                # WHEN both are requested with a small pagesize,
                implicit = self._get(f"people/?{query}&pagesize=3")
                explicit = self._get(f"people/?{query}&pagesize=3&page=1")

                # THEN the bodies and total counts are identical:
                self.assertEqual(implicit.json, explicit.json)
                self.assertEqual(
                    implicit.headers["X-Total-Count"],
                    explicit.headers["X-Total-Count"],
                )

    def test_get_people_with_no_page_and_no_pagesize_still_returns_everything(self):
        # GIVEN neither page nor pagesize,
        # WHEN the people list is requested,
        rv = self._get("people/?keys=handle")

        # THEN the documented contract still holds: all people are returned:
        self.assertEqual(len(rv.json), get_object_count("people"))

    def test_get_people_with_pagesize_larger_than_total_and_no_page_returns_all(
        self,
    ):
        # GIVEN a pagesize larger than the number of people (how API clients
        # ask for "everything" today),
        total = get_object_count("people")

        # WHEN it is sent without page,
        rv = self._get(f"people/?keys=handle&pagesize={total + 100}")

        # THEN all people come back, so such clients are unaffected:
        self.assertEqual(len(rv.json), total)
        self.assertEqual(rv.headers["X-Total-Count"], str(total))

    def test_get_people_with_explicit_page_two_is_unchanged(self):
        # GIVEN an explicit page beyond the first,
        # WHEN it is requested,
        rv = self._get("people/?keys=handle&pagesize=2&page=2")

        # THEN it is served as before (the hook only fills in a missing page):
        everything = self._get("people/?keys=handle&sort=gramps_id").json
        self.assertEqual(rv.json, everything[2:4])

    def test_get_people_with_pagesize_covering_table_and_no_page_skips_paged_path(
        self,
    ):
        # GIVEN a pagesize that covers the whole table, and no page,
        total = get_object_count("people")
        path = f"people/?keys=handle&pagesize={total}"

        # WHEN it is requested while the paged path is being watched,
        with patch(
            "gramps_webapi.api.resources.base.page_handles_in_sql",
            wraps=page_handles_in_sql,
        ) as paged_path:
            rv = self._get(path)

        # THEN it is served by the unpaged path, as before the fix: page 1
        # would be the whole table anyway, and the paged path's one-by-one
        # reads are much slower for a whole table:
        paged_path.assert_not_called()
        self.assertEqual(len(rv.json), total)

    def test_get_people_as_guest_with_pagesize_and_no_page_returns_first_page(self):
        # GIVEN a guest, who reads through the restricted database,
        guest = fetch_header(self.client, role=ROLE_GUEST)
        rv = self.client.get(f"{BASE_URL}/people/?keys=handle", headers=guest)
        visible = len(rv.json)
        self.assertGreater(visible, 1)

        # WHEN pagesize=1 is sent without page,
        rv = self.client.get(f"{BASE_URL}/people/?keys=handle&pagesize=1", headers=guest)

        # THEN one person comes back, and the total counts only visible people:
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(len(rv.json), 1)
        self.assertEqual(rv.headers["X-Total-Count"], str(visible))
