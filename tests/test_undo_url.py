#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2026       Gramps Web API contributors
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

"""Tests for the undo DB URL of PostgreSQL trees."""

from sqlalchemy.engine import make_url

from gramps_webapi.dbloader import postgres_undo_url


def _roundtrip(url):
    return make_url(url.render_as_string(hide_password=False))


def test_postgresUndoUrl_withTcpHost_shouldKeepHostPortAndDatabase():
    # GIVEN the settings of a tree on a TCP server
    dbargs = {"host": "db.example", "port": "5433", "dbname": "gramps"}

    # WHEN the URL is built and parsed again
    url = _roundtrip(postgres_undo_url(dbargs, "gramps", "secret"))

    # THEN every part survives
    assert (url.host, url.port, url.database) == ("db.example", 5433, "gramps")
    assert (url.username, url.password) == ("gramps", "secret")


def test_postgresUndoUrl_withSpecialCharactersInPassword_shouldEscapeThem():
    # GIVEN a password that breaks a hand-formatted URL
    password = "p@ss/w:rd#?%"

    # WHEN the URL is built and parsed again
    url = _roundtrip(postgres_undo_url({"host": "h", "dbname": "g"}, "u", password))

    # THEN the password and host are intact
    assert url.password == password
    assert url.host == "h"


def test_postgresUndoUrl_withUnixSocketDirectory_shouldPassItAsQueryHost():
    # GIVEN a tree whose host is a Unix socket directory, without a port
    dbargs = {"host": "/var/run/postgresql", "port": "", "dbname": "gramps"}

    # WHEN the URL is built and parsed again
    url = _roundtrip(postgres_undo_url(dbargs, "gramps", "secret"))

    # THEN the socket directory is in the query, where libpq looks for it
    assert url.host is None
    assert url.port is None
    assert url.query["host"] == "/var/run/postgresql"
    assert url.database == "gramps"


def test_postgresUndoUrl_withoutCredentials_shouldLeaveThemOut():
    # GIVEN no user name or password (e.g. peer authentication)
    # WHEN the URL is built
    url = postgres_undo_url({"host": "/tmp", "dbname": "gramps"}, None, None)

    # THEN it contains neither, instead of the strings "None"
    assert url.username is None
    assert url.password is None
    assert "None" not in url.render_as_string(hide_password=False)
