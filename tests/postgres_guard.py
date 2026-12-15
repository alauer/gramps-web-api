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

"""Test-environment variables and the guard for the PostgreSQL tests.

The PostgreSQL tests skip themselves when `GRAMPSWEB_TEST_POSTGRES_URL` is
unset. That is right on a laptop and wrong in CI: the conftest once removed
the variable along with the app config, and CI reported green while skipping
every one of them. With `--require-postgres` (or `CI=true` and the URL set),
`PostgresRunTracker` makes such a run fail instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping

import pytest

APP_CONFIG_ENV_PREFIX = "GRAMPSWEB_"
# No config option starts with TEST_ (tests/test_postgres_guard.py checks),
# so these never matter to the app, and the tests need to read them.
TEST_ENV_PREFIX = "GRAMPSWEB_TEST_"
ENV_POSTGRES_URL = TEST_ENV_PREFIX + "POSTGRES_URL"
REQUIRE_POSTGRES_OPTION = "--require-postgres"

# the modules that read ENV_POSTGRES_URL; each must run PostgreSQL tests
POSTGRES_TEST_MODULES = frozenset(
    {
        "tests/test_dry_run.py",
        "tests/test_search_index.py",
        "tests/test_search_oracle.py",
        "tests/test_shared_postgresql.py",
        "tests/test_undodb_postgresql.py",
    }
)

# a SharedPostgreSQL test class, or a `postgresql` backend parameter
_POSTGRES_TEST_PATTERN = re.compile(r"SharedPostgreSQL|[\[-]postgresql[\]-]")


def is_app_config_env_var(name: str) -> bool:
    """Whether an environment variable would end up in the app config."""
    return name.startswith(APP_CONFIG_ENV_PREFIX) and not name.startswith(
        TEST_ENV_PREFIX
    )


def postgres_guard_enabled(environ: Mapping[str, str], required: bool) -> bool:
    """Whether skipped PostgreSQL tests must fail the run.

    `CI=true` with the URL set is enough on its own, so that a new workflow
    that provides a database gets the guard without knowing about the flag.
    """
    in_ci_with_postgres = environ.get("CI", "").lower() == "true" and bool(
        environ.get(ENV_POSTGRES_URL)
    )
    return required or in_ci_with_postgres


def is_postgres_test(nodeid: str) -> bool:
    """Whether a test runs against PostgreSQL, judging by its node ID.

    Only the modules in POSTGRES_TEST_MODULES count: elsewhere, e.g. in this
    guard's own tests, a parameter ID can quote a PostgreSQL node ID.
    """
    module, _, name = nodeid.partition("::")
    return module in POSTGRES_TEST_MODULES and bool(_POSTGRES_TEST_PATTERN.search(name))


def module_of(nodeid: str) -> str:
    """The module path of a node ID."""
    return nodeid.partition("::")[0]


@dataclass
class PostgresRunTracker:
    """Collects test outcomes and lists why the PostgreSQL tests didn't run.

    Fed from `pytest_runtest_logreport`, which under xdist the controller
    receives for every worker, so this works with `-n auto` as well.
    """

    postgres_url_set: bool
    seen_modules: set[str] = field(default_factory=set)
    # outcome of each PostgreSQL test that ran: "passed" or "failed"
    results: dict[str, str] = field(default_factory=dict)
    skipped: set[str] = field(default_factory=set)

    def record(self, nodeid: str, when: str, outcome: str) -> None:
        """Record one phase report of a test."""
        self.seen_modules.add(module_of(nodeid))
        if not is_postgres_test(nodeid):
            return
        if outcome == "skipped":
            self.skipped.add(nodeid)
        elif outcome == "failed":
            # a failure in setup still means the test tried to reach PostgreSQL
            self.results[nodeid] = "failed"
        elif when == "call":
            self.results.setdefault(nodeid, outcome)

    def summary_lines(self) -> list[str]:
        """One line per PostgreSQL test that ran, for the CI log."""
        return [
            f"{outcome.upper()} {nodeid}"
            for nodeid, outcome in sorted(self.results.items())
        ]

    def problems(self) -> list[str]:
        """Why the PostgreSQL tests did not all run; empty if they did."""
        problems = []
        if not self.postgres_url_set:
            problems.append(f"{ENV_POSTGRES_URL} is not set")
        problems += [
            f"{nodeid} was skipped"
            for nodeid in sorted(self.skipped - self.results.keys())
        ]
        ran_modules = {module_of(nodeid) for nodeid in self.results}
        for module in sorted(POSTGRES_TEST_MODULES & self.seen_modules):
            if module not in ran_modules:
                # module-level getenv: without the URL at import time there
                # are no PostgreSQL parameters at all, so nothing is skipped
                problems.append(f"{module} ran no PostgreSQL tests")
        return problems


class PostgresGuardPlugin:
    """Pytest plugin that fails the session if the PostgreSQL tests didn't run.

    Registered by the conftest on the xdist controller (or the only process),
    never on workers: each worker sees a fraction of the tests and would
    complain about the rest.
    """

    def __init__(self, tracker: PostgresRunTracker):
        self.tracker = tracker

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Feed every test phase report to the tracker."""
        self.tracker.record(report.nodeid, report.when, report.outcome)

    def pytest_terminal_summary(self, terminalreporter) -> None:
        """List the PostgreSQL tests that ran, so the CI log shows them.

        Without this a green log says nothing about PostgreSQL, which is
        how nobody noticed that it never ran.
        """
        lines = self.tracker.summary_lines()
        terminalreporter.write_sep("=", f"{len(lines)} PostgreSQL tests ran")
        for line in lines:
            terminalreporter.write_line(line)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        """Turn a run that skipped PostgreSQL tests into a failed one."""
        if session.testscollected == 0:
            # `--collect-only`, `-k` matching nothing: nothing to judge
            return
        problems = self.tracker.problems()
        if not problems:
            return
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_sep("=", "PostgreSQL tests required but not run", red=True)
            for problem in problems:
                reporter.write_line(problem)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
