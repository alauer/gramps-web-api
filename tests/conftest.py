#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026      David Straub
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

"""Pytest configuration."""

import os

import pytest

# Configuration from the environment, such as the dev container's, would
# override the config each test sets up, so tests must never see it.
# GRAMPSWEB_TEST_* configures the tests, not the app (see postgres_guard.py),
# and dropping it once made CI skip every PostgreSQL test without a word.
for _key in [
    key
    for key in os.environ
    if key.startswith("GRAMPSWEB_") and not key.startswith("GRAMPSWEB_TEST_")
]:
    del os.environ[_key]


@pytest.fixture(autouse=True, scope="module")
def clear_dbmanager_caches():
    """Start each test module with empty process-wide tree metadata caches.

    Tests remove trees directly with Gramps, which the caches don't notice,
    and Gramps can give a new tree the directory name of a removed one.
    """
    # imported here so that tests/__init__.py has set up GRAMPSHOME first
    from gramps_webapi.dbmanager import clear_caches

    clear_caches()


# The PostgreSQL guard. Its imports are local, like the one above, which also
# keeps this file's import block free for unrelated changes.


def pytest_addoption(parser):
    """Add the option that makes skipped PostgreSQL tests an error."""
    from tests.postgres_guard import ENV_POSTGRES_URL, REQUIRE_POSTGRES_OPTION

    parser.addoption(
        REQUIRE_POSTGRES_OPTION,
        action="store_true",
        help=f"fail unless the PostgreSQL tests run (needs {ENV_POSTGRES_URL})",
    )


def pytest_configure(config):
    """Register the PostgreSQL guard if it is on."""
    from tests.postgres_guard import (
        ENV_POSTGRES_URL,
        REQUIRE_POSTGRES_OPTION,
        PostgresGuardPlugin,
        PostgresRunTracker,
        postgres_guard_enabled,
    )

    # only the controller sees every report; xdist workers would each see a
    # fraction and complain about the rest
    is_xdist_worker = hasattr(config, "workerinput")
    required = config.getoption(REQUIRE_POSTGRES_OPTION)
    if is_xdist_worker or not postgres_guard_enabled(os.environ, required):
        return
    tracker = PostgresRunTracker(
        postgres_url_set=bool(os.environ.get(ENV_POSTGRES_URL))
    )
    config.pluginmanager.register(PostgresGuardPlugin(tracker), "postgres_guard")
