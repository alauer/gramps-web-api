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

"""Validation and use of custom name format strings."""

import re
import threading
from collections import OrderedDict
from typing import Any, Optional, Sequence

from gramps.gen.config import config
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.display.name import NameDisplay, NameDisplayError
from gramps.gen.display.name import displayer as default_name_displayer
from gramps.gen.lib import Name, Person, Surname
from gramps.gen.utils.grampslocale import GrampsLocale
from marshmallow import ValidationError

from ..const import (
    NAME_FORMAT_CACHE_MAX_SIZE,
    NAME_FORMAT_MAX_LENGTH,
    NAME_FORMAT_REGEXP,
)

_NAME_FORMAT_PATTERN = re.compile(NAME_FORMAT_REGEXP)
# Displayers differ only by language, tree name formats and default format,
# so a few cached ones serve every request.
_NAME_DISPLAYER_CACHE_SIZE = 64
_NAME_DISPLAYERS: OrderedDict[tuple, NameDisplay] = OrderedDict()
_NAME_DISPLAYERS_LOCK = threading.Lock()


def _disconnect_config_callbacks(name_displayer: NameDisplay) -> None:
    """Remove the config callbacks a NameDisplay registers in its constructor.

    The global config keeps every registered callback, and with it the
    displayer, so each new NameDisplay would never be freed.
    """
    for settings in config.callbacks.values():
        for callbacks in settings.values():
            for callback_id, func in list(callbacks):
                if getattr(func, "__self__", None) is name_displayer:
                    config.disconnect(callback_id)


def get_name_displayer(
    locale: GrampsLocale = glocale,
    name_formats: Optional[Sequence[Sequence[Any]]] = None,
) -> NameDisplay:
    """Return a shared NameDisplay for a locale and a tree's name formats.

    Without `name_formats`, the displayer has only the built-in formats.
    The result is shared between requests and threads: only format names
    with it, never change its settings.
    """
    formats = (
        None if name_formats is None else tuple(tuple(fmt) for fmt in name_formats)
    )
    default_format = config.get("preferences.name-format")
    # key by language, not by locale object: locales are created per request
    key = (locale.lang, tuple(locale.language), formats, default_format)
    with _NAME_DISPLAYERS_LOCK:
        name_displayer = _NAME_DISPLAYERS.get(key)
        if name_displayer is not None:
            _NAME_DISPLAYERS.move_to_end(key)
            return name_displayer
    name_displayer = NameDisplay(xlocale=locale)
    _disconnect_config_callbacks(name_displayer)
    if formats is not None:
        name_displayer.set_name_format(list(formats))
        name_displayer.set_default_format(default_format)
    with _NAME_DISPLAYERS_LOCK:
        _NAME_DISPLAYERS[key] = name_displayer
        if len(_NAME_DISPLAYERS) > _NAME_DISPLAYER_CACHE_SIZE:
            _NAME_DISPLAYERS.popitem(last=False)
    return name_displayer


def _sample_name() -> Name:
    """Return a name with every part that a format string can refer to."""
    name = Name()
    name.set_first_name("Given")
    name.set_title("Title")
    name.set_suffix("Suffix")
    name.set_call_name("Call")
    name.set_nick_name("Nick")
    name.set_family_nick_name("Famnick")
    surname = Surname()
    surname.set_prefix("Prefix")
    surname.set_surname("Surname")
    surname.set_connector("Connector")
    name.add_surname(surname)
    return name


def validate_name_format(name_format: str) -> None:
    """Raise a ValidationError if a name format string is not allowed."""
    if len(name_format) > NAME_FORMAT_MAX_LENGTH:
        raise ValidationError(
            f"Name format must be at most {NAME_FORMAT_MAX_LENGTH} characters."
        )
    if not _NAME_FORMAT_PATTERN.match(name_format):
        raise ValidationError("Name format contains characters that are not allowed.")
    cache = NameDisplay.format_funcs
    if name_format not in cache and len(cache) >= NAME_FORMAT_CACHE_MAX_SIZE:
        # Gramps rebuilds cached functions on demand, so clearing is safe
        cache.clear()
    # Gramps logs a SyntaxError and falls back to a function named "errfn",
    # which returns an error text instead of a name; catch both outcomes here
    try:
        default_name_displayer.format_str(_sample_name(), name_format)
    except Exception as exc:
        raise ValidationError("Name format is not valid.") from exc
    if getattr(cache.get(name_format), "__name__", "") == "errfn":
        raise ValidationError("Name format is not valid.")


def _has_text(name: Name) -> bool:
    """Return whether any part of a name that a format can show is filled."""
    return any(
        [name.first_name, name.title, name.suffix, name.call, name.nick, name.famnick]
    ) or any(
        surname.surname or surname.prefix or surname.connector
        for surname in name.surname_list
    )


def format_name(
    name: Name,
    name_format: Optional[str] = None,
    name_displayer: NameDisplay = default_name_displayer,
) -> str:
    """Format a name with a format string, or with the name's own display."""
    if name_format:
        # Gramps keeps literal characters such as "-" for an empty name
        if not _has_text(name):
            return ""
        return name_displayer.format_str(name, name_format)
    return name_displayer.display_name(name)


def raw_sorted_name(
    raw_name: dict, name_displayer: NameDisplay = default_name_displayer
) -> str:
    """Return `name_displayer.sorted_name` of a name, from its raw data.

    Why not Gramps' own `NameDisplay.raw_sorted_name`: for the built-in
    formats it uses separate raw functions (`_raw_lnfn` etc.) that differ
    from the object path, e.g. "Smith," instead of "Smith" for an empty
    given name, so sorting by it would change the order. Instead, this calls
    the very function that `sorted_name` ends up in (Gramps' generated
    "cooked" format function), with the raw surname dicts it would otherwise
    build from the Surname objects. Same text, without creating 53k Person
    objects first.
    """
    fmt_str = _sort_format_string(raw_name.get("sort_as", 0), name_displayer)
    format_function = NameDisplay.format_funcs.get(fmt_str)
    if format_function is None:
        # pylint: disable=protected-access
        format_function = name_displayer._gen_cooked_func(fmt_str)
        NameDisplay.format_funcs[fmt_str] = format_function
    try:
        return format_function(
            raw_name["first_name"],
            raw_name["surname_list"],
            raw_name["suffix"],
            raw_name["title"],
            raw_name["call"],
            raw_name["nick"],
            raw_name["famnick"],
        )
    except (ValueError, TypeError) as exc:
        # the same error `_format_str_base` raises for the object path
        raise NameDisplayError("Incomplete format string") from exc


def _sort_format_string(sort_as: int, name_displayer: NameDisplay) -> str:
    """Return the format string `sorted_name` uses for a name's `sort_as`.

    Mirrors `NameDisplay._is_format_valid`: unknown or inactive formats fall
    back to the default format (0), whose function is the one of the
    displayer's `default_format`.
    """
    formats = name_displayer.name_formats
    entry = formats.get(sort_as)
    if entry is None or not entry[2]:  # (name, fmt_str, active, fn, raw_fn)
        sort_as = Name.DEF
    if sort_as == Name.DEF:
        sort_as = name_displayer.default_format
    if sort_as not in formats or sort_as == Name.DEF:
        # what `set_default_format` would have picked
        sort_as = Name.LNFN
    return formats[sort_as][1]


def format_person_name(
    person: Person,
    name_format: Optional[str] = None,
    name_displayer: NameDisplay = default_name_displayer,
) -> str:
    """Format a person's primary name, as `NameDisplay.display` does by default."""
    if name_format:
        return format_name(person.get_primary_name(), name_format, name_displayer)
    return name_displayer.display(person)
