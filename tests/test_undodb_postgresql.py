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

"""Undo DB schema creation on PostgreSQL.

Skipped unless `GRAMPSWEB_TEST_POSTGRES_URL` is set, see
`test_shared_postgresql.py`.
"""

import threading
import unittest
import uuid
from urllib.parse import quote

from gramps.gen.db.utils import make_database
from sqlalchemy import create_engine, inspect, text

from gramps_webapi.undodb import Base, DbUndoSQL
from gramps_webapi.util import pin_postgres_driver
from tests.test_shared_postgresql import ENV_POSTGRES_URL, POSTGRES_URL

CONCURRENT_OPENERS = 8


def _url_with_search_path(url: str, schema: str) -> str:
    """The URL, with unqualified tables going to `schema`."""
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}options={quote(f'-csearch_path={schema}')}"


@unittest.skipUnless(POSTGRES_URL, f"{ENV_POSTGRES_URL} not set")
class TestUndoSchemaSharedPostgreSQL(unittest.TestCase):
    """The undo tables, created by processes that start at the same time."""

    def setUp(self):
        # a schema of our own, so the tables really are missing: earlier
        # tests have created them in the default one
        self.schema = f"undo_{uuid.uuid4().hex}"
        self.admin_engine = create_engine(pin_postgres_driver(POSTGRES_URL))
        with self.admin_engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        self.url = _url_with_search_path(pin_postgres_driver(POSTGRES_URL), self.schema)

    def tearDown(self):
        with self.admin_engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{self.schema}" CASCADE'))
        self.admin_engine.dispose()

    def _open_undodb_concurrently(self) -> list[BaseException]:
        """Create the schema from several undo DBs at once; return the errors."""
        undodbs = [
            DbUndoSQL(grampsdb=make_database("sqlite"), dburl=self.url)
            for _ in range(CONCURRENT_OPENERS)
        ]
        start = threading.Barrier(CONCURRENT_OPENERS)
        errors: list[BaseException] = []

        def open_undodb(undodb):
            start.wait()
            try:
                undodb._ensure_schema()
            except BaseException as error:  # pylint: disable=broad-except
                errors.append(error)

        threads = [
            threading.Thread(target=open_undodb, args=(undodb,)) for undodb in undodbs
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        return errors

    def test_ensure_schema_concurrentlyOnFreshDatabase_shouldCreateTablesWithoutErrors(
        self,
    ):
        # GIVEN a schema without undo tables, and several undo DBs on it,
        # WHEN they all create their tables at the same moment,
        errors = self._open_undodb_concurrently()

        # THEN none of them fails on another's half-created table,
        self.assertEqual(errors, [])

        # AND every undo table exists:
        engine = create_engine(self.url)
        try:
            tables = set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
        self.assertTrue(set(Base.metadata.tables) <= tables, tables)
