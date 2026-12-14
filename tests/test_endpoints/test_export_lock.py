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

"""A repeated export request joins the export that is running."""

import unittest
from unittest.mock import patch

import pytest
from celery.result import AsyncResult

from gramps_webapi.api import tasks
from gramps_webapi.auth import TaskTree, user_db
from gramps_webapi.auth.const import ROLE_ADMIN, ROLE_OWNER
from gramps_webapi.util.task_state import LOCK_EXPORT, QUEUED, run_tracked

from . import BASE_URL, get_test_client
from .util import fetch_header

EXPORT_URL = BASE_URL + "/exporters/gramps/file"


class TestExportLock(unittest.TestCase):
    """POST /exporters/<ext>/file with a task queue."""

    @classmethod
    def setUpClass(cls):
        cls.client = get_test_client()
        cls.app = cls.client.application

    def setUp(self):
        # a queue is configured, but nothing is sent: the dispatch is a mock
        self.config = patch.dict(
            self.app.config, {"CELERY_CONFIG": {"broker_url": "redis://"}}
        )
        self.config.start()
        self.apply_async = patch.object(tasks.export_db, "apply_async").start()
        self.apply_async.side_effect = lambda kwargs, task_id: AsyncResult(task_id)
        self.addCleanup(patch.stopall)
        self.addCleanup(self.config.stop)

    def tearDown(self):
        # leave no lock behind for the next test
        for task_id in self._dispatched_ids():
            self._finish(task_id, fail=True)

    def _post(self, path=EXPORT_URL, role=ROLE_OWNER):
        rv = self.client.post(path, headers=fetch_header(self.client, role=role))
        assert rv.status_code == 202, rv.json
        return rv.json["task"]["id"]

    def _dispatched_ids(self):
        return [call.kwargs["task_id"] for call in self.apply_async.call_args_list]

    def _finish(self, task_id, fail=False):
        """Run the dispatched task's lifecycle as the worker would."""

        def body():
            if fail:
                raise RuntimeError("export failed")
            return {"file_name": "x"}

        with self.app.app_context():
            try:
                run_tracked(task_id, body)
            except RuntimeError:
                pass

    def _row(self, task_id):
        with self.app.app_context():
            user_db.session.expire_all()
            row = user_db.session.get(TaskTree, task_id)
            user_db.session.expunge(row)
            return row

    def test_post_twice_dispatches_one_task_with_one_id(self):
        # GIVEN no export running,
        # WHEN the same export is requested twice, back to back,
        first = self._post()
        second = self._post()

        # THEN one task was dispatched, and both requests got its id:
        assert self.apply_async.call_count == 1
        assert second == first == self._dispatched_ids()[0]
        row = self._row(first)
        assert row.status == QUEUED
        assert row.lock_key.startswith(f"{LOCK_EXPORT}:")

    def test_post_after_success_starts_a_new_export(self):
        # GIVEN an export that finished,
        first = self._post()
        self._finish(first)
        assert self._row(first).lock_key is None

        # WHEN it is requested again,
        second = self._post()

        # THEN a new task is dispatched:
        assert second != first
        assert self.apply_async.call_count == 2

    def test_post_after_failure_starts_a_new_export(self):
        # GIVEN an export that failed,
        first = self._post()
        self._finish(first, fail=True)
        assert self._row(first).lock_key is None

        # WHEN it is requested again,
        second = self._post()

        # THEN a new task is dispatched:
        assert second != first
        assert self.apply_async.call_count == 2

    def test_post_different_export_does_not_join(self):
        # GIVEN an XML export running,
        xml = self._post()

        # WHEN a different export of the same tree is requested,
        csv = self._post(BASE_URL + "/exporters/csv/file")
        private = self._post(EXPORT_URL + "?private=1")

        # THEN each gets its own task:
        assert len({xml, csv, private}) == 3
        assert self.apply_async.call_count == 3

    def test_post_same_export_by_other_user_does_not_join(self):
        # GIVEN an export requested by an owner,
        owner = self._post(role=ROLE_OWNER)

        # WHEN an admin requests the same export,
        admin = self._post(role=ROLE_ADMIN)

        # THEN the admin gets an export of their own: downloading an export
        # deletes its file, so two users can't share one.
        assert admin != owner
        assert self.apply_async.call_count == 2


def test_export_db_declares_the_export_lock():
    # the decorator argument is what makes run_task lock exports
    assert tasks.export_db.lock_key == LOCK_EXPORT


@pytest.mark.parametrize(
    "kwargs, other",
    [
        ({"extension": "gramps"}, {"extension": "csv"}),
        ({"view_private": True}, {"view_private": False}),
        ({"user_id": "a"}, {"user_id": "b"}),
        ({"options": {"private": False}}, {"options": {"private": True}}),
    ],
)
def test_lock_key_for_differs_by_arguments(kwargs, other):
    from gramps_webapi.util.task_state import lock_key_for

    base = {"tree": "t", "user_id": "u", "extension": "gramps"}
    first = lock_key_for(LOCK_EXPORT, "export_db", {**base, **kwargs})
    second = lock_key_for(LOCK_EXPORT, "export_db", {**base, **other})
    assert first is not None and first != second
    # the column holds 64 characters
    assert len(first) <= 64


def test_lock_key_for_leaves_other_keys_alone():
    from gramps_webapi.util.task_state import LOCK_WRITE, lock_key_for

    assert lock_key_for(LOCK_WRITE, "import_file", {"tree": "t"}) == LOCK_WRITE
    assert lock_key_for(None, "export_media", {"tree": "t"}) is None
