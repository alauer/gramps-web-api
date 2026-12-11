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

"""Sorting people by name from raw data must match sorting the objects.

`sort=name` used to build every Person object just to read one name. The raw
sort key skips that, so it has to produce exactly the same key as
`Sort.by_person_sorted_name_key`, for every name format a name can ask for.
"""

import pytest
from gramps.gen.db.utils import open_database
from gramps.gen.lib import Name, NameOriginType, Person, Surname
from gramps.gen.lib.json_utils import data_to_object, object_to_data, remove_object

from gramps_webapi.api.access import AccessPolicy, RestrictedDb
from gramps_webapi.api.name_format import get_name_displayer, raw_sorted_name
from gramps_webapi.api.resources import sort
from tests import ExampleDbSQLite
from tests.test_privacy_canary import _plant

TREE_NAME = "sort_raw_name"
CUSTOM_FORMAT = (-1, "Custom", "%f %l (%n) %t", True)
INACTIVE_FORMAT = (-2, "Inactive", "%l %f", False)


@pytest.fixture(scope="module")
def db():
    """The example tree, with privacy canaries."""
    ExampleDbSQLite(name=TREE_NAME)
    database = open_database(TREE_NAME, force_unlock=True)
    _plant(database)
    yield database
    database.close()


def _surname(surname, prefix="", connector="", primary=True, origin=None):
    result = Surname()
    result.set_surname(surname)
    result.set_prefix(prefix)
    result.set_connector(connector)
    result.set_primary(primary)
    if origin is not None:
        result.set_origintype(NameOriginType(origin))
    return result


def _name(first="", surnames=(), suffix="", sort_as=0, **parts):
    name = Name()
    name.set_first_name(first)
    name.set_surname_list(list(surnames))
    name.set_suffix(suffix)
    name.set_sort_as(sort_as)
    name.set_title(parts.get("title", ""))
    name.set_nick_name(parts.get("nick", ""))
    name.set_call_name(parts.get("call", ""))
    name.set_family_nick_name(parts.get("famnick", ""))
    return name


EDGE_CASE_NAMES = [
    _name("Ann", [_surname("Smith")]),
    _name("", [_surname("Smith")]),  # Gramps' raw LNFN would give "Smith,"
    _name("Ann", []),
    _name(),
    _name("Ann Marie", [_surname("Berg", prefix="van der")], "Jr."),
    _name(
        "Jo",
        [_surname("Garcia", connector="y"), _surname("Lopez", primary=False)],
    ),
    _name("Jo", [_surname("Smith", connector="-"), _surname("Jones", primary=False)]),
    _name("Olaf", [_surname("Eriksson", origin=NameOriginType.PATRONYMIC)]),
    _name("Ann", [_surname("Smith")], sort_as=3),  # FNLN
    _name("Ann", [_surname("Smith")], sort_as=2),  # FN
    _name("Ann", [_surname("Smith")], sort_as=4),  # LNFNP
    _name("Ann", [_surname("Smith")], sort_as=5),  # PTFN, inactive
    _name("Ann", [_surname("Smith")], sort_as=-1, nick="Annie", title="Dr."),
    _name("Ann", [_surname("Smith")], sort_as=-2),  # inactive custom
    _name("Ann", [_surname("Smith")], sort_as=-99),  # unknown format
    _name("Ünal", [_surname("Çelik")]),
]


def _raw(name):
    """The raw data of a name, as read from the database."""
    return remove_object(object_to_data(name))


@pytest.mark.parametrize("formats", [None, [CUSTOM_FORMAT, INACTIVE_FORMAT]])
@pytest.mark.parametrize("name", EDGE_CASE_NAMES)
def test_raw_sorted_name_matches_sorted_name(name, formats):
    """Given any name and format, the raw text equals `sorted_name`."""
    # GIVEN a displayer with or without the tree's custom formats
    name_displayer = get_name_displayer(name_formats=formats)

    # WHEN the sort name is computed from raw data
    from_raw = raw_sorted_name(_raw(name), name_displayer)

    # THEN it is the text Gramps computes from the Name object
    assert from_raw == name_displayer.sorted_name(name)


def test_raw_sorted_name_with_other_default_format():
    """Given a tree default other than LNFN, "default" uses that format."""
    # GIVEN a displayer whose default format is "Given Surname Suffix"
    name_displayer = get_name_displayer(name_formats=[CUSTOM_FORMAT])
    original_default = name_displayer.get_default_format()
    name_displayer.set_default_format(Name.FNLN)
    try:
        name = _name("Ann", [_surname("Smith")])

        # WHEN / THEN the raw text follows the changed default
        assert raw_sorted_name(_raw(name), name_displayer) == "Ann Smith"
        assert raw_sorted_name(_raw(name), name_displayer) == (
            name_displayer.sorted_name(name)
        )
    finally:
        name_displayer.set_default_format(original_default)


def _person_with(name):
    person = Person()
    person.set_handle("h")
    person.set_primary_name(name)
    return person


@pytest.mark.parametrize("name", EDGE_CASE_NAMES)
def test_raw_name_key_matches_object_key(name):
    """Given a raw person, the raw `name` key equals the object sort key."""
    # GIVEN a person and its raw data
    person = _person_with(name)
    data = remove_object(object_to_data(person))

    # WHEN both sort keys are computed
    raw_key = sort.get_raw_sort_key_functions("Person")["name"](data)
    object_key = sort.Sort(None).by_person_sorted_name_key(person)

    # THEN they are identical
    assert raw_key == object_key


@pytest.mark.parametrize("restricted", [False, True])
@pytest.mark.parametrize("args", [["name"], ["-name"], ["name", "-change"]])
def test_example_tree_same_order_as_sort_objects(db, restricted, args):
    """Given the example tree, raw sorting equals sorting the objects."""
    # GIVEN the example tree, possibly as seen without private records
    database = RestrictedDb(db, AccessPolicy(view_private=False)) if restricted else db
    handles = sorted(database.get_person_handles())

    # WHEN people are sorted by raw data and by objects
    by_raw_data = sort.sort_handles_by_raw_data(database, "Person", handles, args)
    objects = [database.get_person_from_handle(handle) for handle in handles]
    by_objects = [
        obj.handle for obj in sort.sort_objects(database, "Person", objects, args)
    ]

    # THEN the order is the same (ties: both are broken by handle)
    assert by_raw_data is not None
    assert by_raw_data == by_objects


def test_name_sort_is_not_sql_sortable(db):
    """`name` is sorted from raw data, never claimed to be sortable in SQL."""
    # GIVEN / WHEN asking for an SQL page sorted by name
    page = sort.page_handles_in_sql(db, "Person", ["name"], 0, 10)

    # THEN it is refused, so base.py falls back to the raw-data sort
    assert page is None


def test_name_key_only_for_people():
    """Other classes keep sorting `name` through their objects."""
    assert "name" not in sort.get_raw_sort_key_functions("Family")
    assert "name" not in sort.get_raw_sort_key_functions("Repository")


def test_raw_name_survives_round_trip():
    """Guard: the raw data used in these tests is what a database returns."""
    name = EDGE_CASE_NAMES[4]
    assert data_to_object(_raw(name)).serialize() == name.serialize()
