#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026      Palace fork contributors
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

"""Only tree owners and site admins may export the whole tree.

A full export holds the whole tree in memory for minutes. Two of them at
once took a NAS down, so the export endpoints need a permission that
editors (and automated editor accounts) don't have, while their
everyday read/add/edit/delete keeps working.
"""

import os
import unittest
import uuid
from typing import Dict
from unittest.mock import patch

from gramps.cli.clidbman import CLIDbManager
from gramps.gen.dbstate import DbState

from gramps_webapi.app import create_app
from gramps_webapi.auth import add_user, user_db
from gramps_webapi.auth.const import (
    ACCESS_TOKEN_SCOPE_PERMISSIONS,
    ACCESS_TOKEN_SCOPE_SYNC,
    PERM_EXPORT_TREE,
    PERMISSIONS,
    ROLE_ADMIN,
    ROLE_CONTRIBUTOR,
    ROLE_EDITOR,
    ROLE_GUEST,
    ROLE_MEMBER,
    ROLE_OWNER,
)
from gramps_webapi.const import ENV_CONFIG_FILE, TEST_AUTH_CONFIG

EXPORT_FILE_URL = "/api/exporters/gramps/file"
SYNC_TOKENS_URL = f"/api/users/-/access-tokens/{ACCESS_TOKEN_SCOPE_SYNC}/tokens/"
PASSWORD = "123"
USERS_BY_ROLE = {
    ROLE_ADMIN: "admin",
    ROLE_OWNER: "owner",
    ROLE_EDITOR: "editor",
    ROLE_CONTRIBUTOR: "contributor",
    ROLE_MEMBER: "member",
    ROLE_GUEST: "guest",
}
ROLES_ALLOWED_TO_EXPORT = (ROLE_ADMIN, ROLE_OWNER)
ROLES_DENIED_EXPORT = (ROLE_EDITOR, ROLE_CONTRIBUTOR, ROLE_MEMBER, ROLE_GUEST)


class TestExportTreePermissionGrants(unittest.TestCase):
    """Which roles and token scopes carry the ExportTree permission."""

    def test_permissions_owner_and_admin_roles_should_include_export_tree(self):
        # GIVEN the role permission table,
        # WHEN we look up the roles that may export,
        # THEN each of them holds ExportTree:
        for role in ROLES_ALLOWED_TO_EXPORT:
            with self.subTest(role=role):
                self.assertIn(PERM_EXPORT_TREE, PERMISSIONS[role])

    def test_permissions_editor_and_lower_roles_should_not_include_export_tree(
        self,
    ):
        # GIVEN the role permission table,
        # WHEN we look up every role below owner (and the negative roles),
        # THEN none of them holds ExportTree:
        for role in (*ROLES_DENIED_EXPORT, -1, -2):
            with self.subTest(role=role):
                self.assertNotIn(PERM_EXPORT_TREE, PERMISSIONS[role])

    def test_access_token_scope_permissions_sync_scope_should_not_allow_export_tree(
        self,
    ):
        # GIVEN the allowlist for JWTs exchanged from persistent sync tokens,
        # WHEN we check it for ExportTree,
        # THEN it is absent, so a sync device can never trigger an export:
        self.assertNotIn(
            PERM_EXPORT_TREE, ACCESS_TOKEN_SCOPE_PERMISSIONS[ACCESS_TOKEN_SCOPE_SYNC]
        )


class TestExportEndpointPermissions(unittest.TestCase):
    """The export endpoints answer 403 to every role below owner."""

    @classmethod
    def setUpClass(cls):
        cls.tree_name = f"Test Export Permissions {uuid.uuid4().hex[:8]}"
        cls.dbman = CLIDbManager(DbState())
        dirpath, _name = cls.dbman.create_new_db_cli(cls.tree_name, dbid="sqlite")
        tree = os.path.basename(dirpath)
        with patch.dict("os.environ", {ENV_CONFIG_FILE: TEST_AUTH_CONFIG}):
            cls.app = create_app(
                config={"TESTING": True, "RATELIMIT_ENABLED": False},
                config_from_env=False,
            )
        cls.client = cls.app.test_client()
        with cls.app.app_context():
            user_db.create_all()
            for role, name in USERS_BY_ROLE.items():
                add_user(name=name, password=PASSWORD, role=role, tree=tree)
        cls.headers_by_role = {}

    @classmethod
    def tearDownClass(cls):
        cls.dbman.remove_database(cls.tree_name)

    def _headers(self, role: int) -> Dict[str, str]:
        # tokens live 15 minutes, far longer than this class runs
        if role not in self.headers_by_role:
            rv = self.client.post(
                "/api/token/",
                json={"username": USERS_BY_ROLE[role], "password": PASSWORD},
            )
            self.assertEqual(rv.status_code, 200)
            self.headers_by_role[role] = {
                "Authorization": f"Bearer {rv.json['access_token']}"
            }
        return self.headers_by_role[role]

    def _sync_headers(self, role: int) -> Dict[str, str]:
        rv = self.client.post(
            SYNC_TOKENS_URL,
            headers=self._headers(role),
            json={"label": f"device-{uuid.uuid4().hex[:8]}"},
        )
        self.assertEqual(rv.status_code, 201)
        rv = self.client.post("/api/token/sync/", json={"token": rv.json["token"]})
        self.assertEqual(rv.status_code, 200)
        return {"Authorization": f"Bearer {rv.json['access_token']}"}

    def test_post_exporter_file_as_role_below_owner_should_return_403_and_never_queue_export(
        self,
    ):
        for role in ROLES_DENIED_EXPORT:
            with self.subTest(role=role):
                # GIVEN a logged-in user below owner,
                headers = self._headers(role)
                # WHEN they ask for a background export,
                with patch(
                    "gramps_webapi.api.resources.exporters.run_task"
                ) as run_task:
                    rv = self.client.post(EXPORT_FILE_URL, headers=headers)
                # THEN it is refused and nothing was queued:
                self.assertEqual(rv.status_code, 403)
                run_task.assert_not_called()

    def test_post_exporter_file_as_owner_or_admin_should_return_201_with_download_url(
        self,
    ):
        for role in ROLES_ALLOWED_TO_EXPORT:
            with self.subTest(role=role):
                # GIVEN a logged-in owner or admin,
                headers = self._headers(role)
                # WHEN they ask for an export (no Celery here, so it runs inline),
                rv = self.client.post(EXPORT_FILE_URL, headers=headers)
                # THEN it succeeds and the file can be downloaded:
                self.assertEqual(rv.status_code, 201)
                rv = self.client.get(rv.json["url"], headers=headers)
                self.assertEqual(rv.status_code, 200)

    def test_get_exporter_file_as_role_below_owner_should_return_403_and_never_run_export(
        self,
    ):
        for role in ROLES_DENIED_EXPORT:
            with self.subTest(role=role):
                # GIVEN a logged-in user below owner,
                headers = self._headers(role)
                # WHEN they ask for the synchronous export,
                with patch(
                    "gramps_webapi.api.resources.exporters.run_export"
                ) as run_export:
                    rv = self.client.get(EXPORT_FILE_URL, headers=headers)
                # THEN it is refused before any export work starts:
                self.assertEqual(rv.status_code, 403)
                run_export.assert_not_called()

    def test_get_exporter_file_as_owner_or_admin_should_return_200_with_file(self):
        for role in ROLES_ALLOWED_TO_EXPORT:
            with self.subTest(role=role):
                # GIVEN a logged-in owner or admin,
                headers = self._headers(role)
                # WHEN they ask for the synchronous export,
                rv = self.client.get(f"{EXPORT_FILE_URL}?compress=0", headers=headers)
                # THEN they get the Gramps XML file:
                self.assertEqual(rv.status_code, 200)
                self.assertIn(b"<database", rv.data)

    def test_get_exporter_file_processed_as_editor_should_return_403_for_owners_export(
        self,
    ):
        # GIVEN an export that an owner has created,
        rv = self.client.post(EXPORT_FILE_URL, headers=self._headers(ROLE_OWNER))
        self.assertEqual(rv.status_code, 201)
        download_url = rv.json["url"]
        # WHEN an editor tries to download it,
        rv = self.client.get(download_url, headers=self._headers(ROLE_EDITOR))
        # THEN it is refused, and the file is still there for the owner:
        self.assertEqual(rv.status_code, 403)
        rv = self.client.get(download_url, headers=self._headers(ROLE_OWNER))
        self.assertEqual(rv.status_code, 200)

    def test_post_exporter_file_with_owners_sync_token_should_return_403(self):
        # GIVEN an access token that an owner's sync device exchanged,
        headers = self._sync_headers(ROLE_OWNER)
        # WHEN the device asks for an export,
        with patch("gramps_webapi.api.resources.exporters.run_task") as run_task:
            rv = self.client.post(EXPORT_FILE_URL, headers=headers)
        # THEN it is refused, because the sync scope never carries ExportTree:
        self.assertEqual(rv.status_code, 403)
        run_task.assert_not_called()

    def test_exporter_listing_as_editor_should_still_return_200(self):
        # GIVEN a logged-in editor,
        headers = self._headers(ROLE_EDITOR)
        # WHEN they list the exporters (metadata only, nothing is exported),
        # THEN that still works, so clients can render their UI:
        rv = self.client.get("/api/exporters/", headers=headers)
        self.assertEqual(rv.status_code, 200)
        rv = self.client.get("/api/exporters/gramps", headers=headers)
        self.assertEqual(rv.status_code, 200)

    def test_note_crud_as_editor_should_still_work_after_export_lockdown(self):
        # GIVEN a logged-in editor (the role of the automated genealogist account),
        headers = self._headers(ROLE_EDITOR)
        handle = uuid.uuid4().hex
        note = {
            "_class": "Note",
            "handle": handle,
            "text": {"_class": "StyledText", "string": "Editor note."},
        }
        # WHEN they add, read, edit and delete a note and read the people list,
        created = self.client.post("/api/notes/", json=note, headers=headers)
        read = self.client.get(f"/api/notes/{handle}", headers=headers)
        note["text"]["string"] = "Edited by the editor."
        edited = self.client.put(f"/api/notes/{handle}", json=note, headers=headers)
        reread = self.client.get(f"/api/notes/{handle}", headers=headers)
        deleted = self.client.delete(f"/api/notes/{handle}", headers=headers)
        gone = self.client.get(f"/api/notes/{handle}", headers=headers)
        people = self.client.get("/api/people/?pagesize=1", headers=headers)
        # THEN every step succeeds as before:
        self.assertEqual(created.status_code, 201)
        self.assertEqual(read.status_code, 200)
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(reread.json["text"]["string"], "Edited by the editor.")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(gone.status_code, 404)
        self.assertEqual(people.status_code, 200)
