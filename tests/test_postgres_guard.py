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

"""Tests for the test-environment scrub and the PostgreSQL guard."""

import os
from types import SimpleNamespace

import pytest

from gramps_webapi.config import DefaultConfig
from tests.postgres_guard import (
    ENV_POSTGRES_URL,
    PostgresGuardPlugin,
    PostgresRunTracker,
    is_app_config_env_var,
    is_postgres_test,
    postgres_guard_enabled,
)

SHARED_PG_TEST = (
    "tests/test_shared_postgresql.py::TestSharedPostgreSQLIsolation::test_search"
)
SEARCH_INDEX_PG_TEST = "tests/test_search_index.py::test_add[postgresql]"
SEARCH_INDEX_SQLITE_TEST = "tests/test_search_index.py::test_add[sqlite]"
ORACLE_PG_TEST = (
    "tests/test_search_oracle.py::test_search_matches_oracle[postgresql-owner]"
)
UNRELATED_TEST = "tests/test_api/test_people.py::TestPeople::test_get_people"


def _tracker_with_url():
    return PostgresRunTracker(postgres_url_set=True)


def _record_pass(tracker, nodeid):
    for when in ("setup", "call", "teardown"):
        tracker.record(nodeid, when, "passed")


def test_is_app_config_env_var_withAppConfigVar_shouldBeTrue():
    # GIVEN / WHEN / THEN an ordinary app setting is scrubbed:
    assert is_app_config_env_var("GRAMPSWEB_TREE")


def test_is_app_config_env_var_withTestVar_shouldBeFalse():
    # GIVEN / WHEN / THEN the variables that configure the tests survive:
    assert not is_app_config_env_var(ENV_POSTGRES_URL)
    assert not is_app_config_env_var("GRAMPSWEB_TEST_ADDONS_DIR")


def test_is_app_config_env_var_withUnrelatedVar_shouldBeFalse():
    # GIVEN / WHEN / THEN nothing outside the prefix is touched:
    assert not is_app_config_env_var("PATH")


def test_defaultConfig_noOptionStartsWithTest_soTestVarsCannotConfigureTheApp():
    # GIVEN the app config options, which `from_prefixed_env` fills from
    # GRAMPSWEB_<OPTION>:
    options = [name for name in vars(DefaultConfig) if name.isupper()]

    # WHEN we look for any that a GRAMPSWEB_TEST_* variable would set,
    clashing = [name for name in options if name.startswith("TEST_")]

    # THEN there are none, so keeping those variables is safe:
    assert options, "DefaultConfig has no options; the check is broken"
    assert clashing == []


def test_conftest_scrub_afterImport_shouldLeaveNoAppConfigInEnvironment():
    # GIVEN the environment the conftest scrubbed at import time,
    # WHEN we look for variables the app would read as config,
    leaked = [key for key in os.environ if is_app_config_env_var(key)]

    # THEN there are none:
    assert leaked == []


@pytest.mark.parametrize(
    "nodeid",
    [SHARED_PG_TEST, SEARCH_INDEX_PG_TEST, ORACLE_PG_TEST],
)
def test_is_postgres_test_withPostgresNodeId_shouldBeTrue(nodeid):
    assert is_postgres_test(nodeid)


@pytest.mark.parametrize(
    "nodeid",
    [
        SEARCH_INDEX_SQLITE_TEST,
        UNRELATED_TEST,
        # the module name alone must not count
        "tests/test_shared_postgresql.py::test_helper",
        # nor a node ID quoted in another module's parameter ID
        f"tests/test_postgres_guard.py::test_is_postgres_test[{SHARED_PG_TEST}]",
    ],
)
def test_is_postgres_test_withOtherNodeId_shouldBeFalse(nodeid):
    assert not is_postgres_test(nodeid)


@pytest.mark.parametrize(
    "environ, required, expected",
    [
        ({}, False, False),
        ({}, True, True),
        ({"CI": "true"}, False, False),
        ({ENV_POSTGRES_URL: "postgresql://x"}, False, False),
        ({"CI": "true", ENV_POSTGRES_URL: "postgresql://x"}, False, True),
        ({"CI": "TRUE", ENV_POSTGRES_URL: "postgresql://x"}, False, True),
        ({"CI": "true", ENV_POSTGRES_URL: ""}, False, False),
    ],
)
def test_postgres_guard_enabled_withEnvironmentAndFlag_shouldMatchTable(
    environ, required, expected
):
    assert postgres_guard_enabled(environ, required) is expected


def test_tracker_problems_withAllPostgresTestsPassed_shouldBeEmpty():
    # GIVEN a run in which every PostgreSQL module ran its PostgreSQL tests:
    tracker = _tracker_with_url()
    for nodeid in (SHARED_PG_TEST, SEARCH_INDEX_PG_TEST, ORACLE_PG_TEST):
        _record_pass(tracker, nodeid)
    _record_pass(tracker, SEARCH_INDEX_SQLITE_TEST)

    # WHEN / THEN nothing is wrong:
    assert tracker.problems() == []


def test_tracker_summary_lines_withPassedAndFailedPostgresTests_shouldListEachOnce():
    # GIVEN one PostgreSQL test that passed, one whose setup failed, one SQLite:
    tracker = _tracker_with_url()
    _record_pass(tracker, SHARED_PG_TEST)
    tracker.record(SEARCH_INDEX_PG_TEST, "setup", "failed")
    _record_pass(tracker, SEARCH_INDEX_SQLITE_TEST)

    # WHEN we ask for the log lines,
    lines = tracker.summary_lines()

    # THEN each PostgreSQL test appears once with its outcome, sorted:
    assert lines == [
        f"FAILED {SEARCH_INDEX_PG_TEST}",
        f"PASSED {SHARED_PG_TEST}",
    ]


def test_tracker_problems_withUrlUnset_shouldReportIt():
    # GIVEN a required run without the URL,
    tracker = PostgresRunTracker(postgres_url_set=False)

    # WHEN / THEN that is the first thing reported:
    assert tracker.problems() == [f"{ENV_POSTGRES_URL} is not set"]


def test_tracker_problems_withSkippedPostgresTest_shouldReportIt():
    # GIVEN a PostgreSQL test that skipped in setup (unittest.skipUnless):
    tracker = _tracker_with_url()
    tracker.record(SHARED_PG_TEST, "setup", "skipped")

    # WHEN / THEN the skip, and its module's lack of PostgreSQL tests, show:
    assert tracker.problems() == [
        f"{SHARED_PG_TEST} was skipped",
        "tests/test_shared_postgresql.py ran no PostgreSQL tests",
    ]


def test_tracker_problems_withModuleThatCollectedNoPostgresParams_shouldReportIt():
    # GIVEN a module that read the URL at import time, saw nothing, and so
    # only has SQLite parameters, none of which skip:
    tracker = _tracker_with_url()
    _record_pass(tracker, SEARCH_INDEX_SQLITE_TEST)

    # WHEN / THEN the module is reported even though nothing was skipped:
    assert tracker.problems() == ["tests/test_search_index.py ran no PostgreSQL tests"]


def test_tracker_problems_withFailedPostgresSetup_shouldCountAsRun():
    # GIVEN a PostgreSQL test whose setup failed (e.g. wrong password):
    tracker = _tracker_with_url()
    tracker.record(SEARCH_INDEX_PG_TEST, "setup", "failed")

    # WHEN / THEN the guard stays out of it; the failure already fails the run:
    assert tracker.problems() == []


def test_tracker_problems_withModuleNotSelected_shouldNotReportIt():
    # GIVEN a run of an unrelated subset (e.g. `pytest tests/test_api`):
    tracker = _tracker_with_url()
    _record_pass(tracker, UNRELATED_TEST)

    # WHEN / THEN modules that weren't selected aren't held against it:
    assert tracker.problems() == []


class _FakeReporter:
    def __init__(self):
        self.lines = []

    def write_sep(self, sep, title, **kwargs):
        self.lines.append(title)

    def write_line(self, line, **kwargs):
        self.lines.append(line)


def _fake_session(testscollected, reporter):
    pluginmanager = SimpleNamespace(get_plugin=lambda name: reporter)
    return SimpleNamespace(
        testscollected=testscollected,
        exitstatus=pytest.ExitCode.OK,
        config=SimpleNamespace(pluginmanager=pluginmanager),
    )


def test_plugin_sessionfinish_withSkippedPostgresTest_shouldFailTheRun():
    # GIVEN a green run whose PostgreSQL test was skipped:
    plugin = PostgresGuardPlugin(_tracker_with_url())
    plugin.pytest_runtest_logreport(
        SimpleNamespace(nodeid=SHARED_PG_TEST, when="setup", outcome="skipped")
    )
    reporter = _FakeReporter()
    session = _fake_session(testscollected=1, reporter=reporter)

    # WHEN the session finishes,
    plugin.pytest_sessionfinish(session)

    # THEN it fails, and says why:
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
    assert reporter.lines[0] == "PostgreSQL tests required but not run"
    assert f"{SHARED_PG_TEST} was skipped" in reporter.lines


def test_plugin_sessionfinish_withPostgresTestsRun_shouldLeaveExitStatus():
    # GIVEN a run in which the PostgreSQL tests ran:
    plugin = PostgresGuardPlugin(_tracker_with_url())
    for when in ("setup", "call", "teardown"):
        plugin.pytest_runtest_logreport(
            SimpleNamespace(nodeid=SHARED_PG_TEST, when=when, outcome="passed")
        )
    session = _fake_session(testscollected=1, reporter=_FakeReporter())

    # WHEN the session finishes,
    plugin.pytest_sessionfinish(session)

    # THEN the exit status is untouched:
    assert session.exitstatus == pytest.ExitCode.OK


def test_plugin_sessionfinish_withNothingCollected_shouldLeaveExitStatus():
    # GIVEN a required run that collected nothing (`--collect-only`, `-k`),
    plugin = PostgresGuardPlugin(PostgresRunTracker(postgres_url_set=False))
    session = _fake_session(testscollected=0, reporter=_FakeReporter())

    # WHEN the session finishes,
    plugin.pytest_sessionfinish(session)

    # THEN there is nothing to judge:
    assert session.exitstatus == pytest.ExitCode.OK
