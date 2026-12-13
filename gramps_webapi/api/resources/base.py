#
# Gramps Web API - A RESTful API for the Gramps genealogy program
#
# Copyright (C) 2020-2025      David Straub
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

"""Base for Gramps object API resources."""

from typing import Any, Iterator, TypeVar

from flask import abort, request
from flask_jwt_extended import get_jwt_identity
from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.db.base import DbReadBase
from gramps.gen.db.dbconst import CLASS_TO_KEY_MAP
from gramps.gen.errors import HandleError
from gramps.gen.lib.json_utils import data_to_object
from gramps.gen.lib.primaryobj import BasicPrimaryObject as GrampsObject
from gramps.gen.proxy.proxybase import ProxyDbBase
from gramps.gen.utils.grampslocale import GrampsLocale
from marshmallow import Schema, post_load
from webargs import fields, validate

from gramps_webapi.types import ResponseReturnValue

from ...auth.const import PERM_ADD_OBJ, PERM_DEL_OBJ, PERM_EDIT_OBJ
from ...const import GRAMPS_OBJECT_PLURAL
from ..auth import require_permissions
from ..blueprint import api_blueprint
from ..cache import request_cache_decorator
from ..name_format import validate_name_format
from ..tasks import (
    run_task,
    update_media_usage_task,
    update_search_indices_from_transaction,
)
from ..util import (
    check_quota_people,
    get_db_handle,
    get_locale_for_language,
    get_tree_from_jwt_or_fail,
    gramps_object_from_dict,
    update_usage_people,
)
from . import ProtectedResource, Resource
from .delete import delete_object, remove_deleted_from_search_indices
from .emit import GrampsJSONEncoder
from .filters import apply_filter
from .match import match_dates
from .schemas import DateFormatQueryArgs
from .sort import page_handles_in_sql, sort_handles_by_raw_data, sort_objects
from .util import (
    abort_with_message,
    add_object,
    filter_missing_files,
    fix_object_dict,
    get_backlinks,
    get_extended_attributes,
    get_reference_profile_for_object,
    get_soundex,
    hash_object,
    transaction_to_json,
    update_object,
    validate_object_dict,
)

T = TypeVar("T", bound=GrampsObject)

# items per page when a list request names a page but no page size
DEFAULT_PAGESIZE = 20

# A page that holds a large share of its table is read differently, see
# `is_large_share`. Measured on the lab PostgreSQL tree (53k people, 184k
# events, convert-while-streaming in all cases):
# - Reading by scan instead of by handle: for a guest, whose batch read also
#   looks up visibility a batch at a time, the scan wins from about half the
#   table on (53k people, whole table: 4.7 s scan vs 7.3 s by handle). For an
#   owner both are within ~10 % from there on; below it, by handle wins.
SCAN_PAGE_SHARE = 0.5
# - Sorting as whole objects instead of by raw data plus a page read: the
#   object sort reads the table once, the raw sort reads it once for the
#   keys and again for the page. The object sort costs the same for any page
#   size (owner ~4.0 s, guest ~5.3 s for 53k people) and wins from ~85 % of
#   the table on for an owner, ~75 % for a guest. It is also what master
#   does for every page, so it can't be slower than master.
OBJECT_SORT_PAGE_SHARE = 0.8


def is_large_share(count: int, total: int, share: float) -> bool:
    """Whether `count` objects are at least `share` of `total`."""
    return total > 0 and count >= share * total


def _page_length(total: int, offset: int, pagesize: int) -> int:
    """Number of objects on a page of `total` objects."""
    return max(0, min(pagesize, total - offset))


def _scan_raw_data(
    db: DbReadBase, obj_key: int, handles: list[str]
) -> Iterator[tuple[str, Any]]:
    """Yield (handle, raw data) of the objects with the given handles, scanning.

    The scan is the database's `_iter_raw_data`, so it is scoped and
    filtered exactly like a full listing: to the tree on SharedPostgreSQL,
    to visible, sanitized objects on a `RestrictedDb`.
    """
    wanted = set(handles)
    for handle, data in db._iter_raw_data(obj_key):
        if handle in wanted:
            yield handle, data


class GrampsObjectResourceHelper(GrampsJSONEncoder):
    """Gramps object helper class."""

    gramps_class_name: str

    def full_object(self, obj: T, args: dict, locale: GrampsLocale = glocale) -> T:
        """Get the full object with extended attributes and backlinks."""
        if args.get("backlinks"):
            obj.backlinks = get_backlinks(self.db_handle, obj.handle)
        if args.get("soundex"):
            if self.gramps_class_name not in ["Person", "Family"]:
                abort_with_message(
                    422, f"Option soundex is not allowed for {self.gramps_class_name}"
                )
            obj.soundex = get_soundex(self.db_handle, obj, self.gramps_class_name)
        obj = self.object_extend(obj, args, locale=locale)
        if args.get("profile") and (
            "all" in args["profile"] or "references" in args["profile"]
        ):
            if not hasattr(obj, "profile"):
                # create profile if doesn't exist
                obj.profile = {}
            obj.profile["references"] = get_reference_profile_for_object(
                self.db_handle,
                obj,
                locale=locale,
                name_format=args.get("name_format"),
            )
        return obj

    def object_extend(self, obj: T, args: dict, locale: GrampsLocale = glocale) -> T:
        """Extend the base object attributes as needed."""
        if "extend" in args:
            obj.extended = get_extended_attributes(self.db_handle, obj, args)
        return obj

    def sort_objects(
        self, objects: list[GrampsObject], args: dict, locale: GrampsLocale = glocale
    ) -> list:
        """Sort the list of objects as needed."""
        return sort_objects(
            self.db_handle, self.gramps_class_name, objects, args, locale=locale
        )

    def match_dates(self, objects: list[GrampsObject], date: str) -> list[GrampsObject]:
        """If supported filter objects using date mask."""
        if self.gramps_class_name in ["Event", "Media", "Citation"]:
            return match_dates(objects, date)
        return objects

    @property
    def db_handle(self) -> DbReadBase:
        """Get the readonly database instance."""
        return get_db_handle(readonly=True)

    @property
    def db_handle_writable(self) -> DbReadBase:
        """Get the writable database instance."""
        return get_db_handle(readonly=False)

    def get_object_from_gramps_id(self, gramps_id: str) -> GrampsObject:
        """Get the object given a Gramps ID."""
        query_method = self.db_handle.method(
            "get_%s_from_gramps_id", self.gramps_class_name
        )
        return query_method(gramps_id)

    def get_object_from_handle(self, handle: str) -> GrampsObject:
        """Get the object given a Gramps handle."""
        query_method = self.db_handle.method(
            "get_%s_from_handle", self.gramps_class_name
        )
        return query_method(handle)

    def get_objects_from_handles(
        self, handles: list[str], total_objects: int = 0
    ) -> list[GrampsObject]:
        """Get the objects with the given handles, in the order of the handles.

        Handles of objects that don't exist (any more) or that the database
        hides are left out. Reads a batch of objects per query where the
        database can, instead of one query per object, which on a networked
        PostgreSQL server costs a round trip each. If the handles are a
        large share of the `total_objects` of their class, scans the table
        instead.
        """
        db = self.db_handle
        read_many = getattr(db, "_get_raw_data_many", None)
        if read_many is None or isinstance(db, ProxyDbBase):
            # Gramps proxies decide what is visible per object, and their
            # inherited batch read would bypass that
            return self._get_objects_one_by_one(handles)
        obj_key = CLASS_TO_KEY_MAP[self.gramps_class_name]
        if is_large_share(len(handles), total_objects, SCAN_PAGE_SHARE):
            rows = _scan_raw_data(db, obj_key, handles)
        else:
            rows = read_many(obj_key, handles)
        # Converted while streaming, not after collecting all raw data: tens
        # of thousands of raw dicts kept alive while the objects are built
        # make every cyclic GC pass walk them too, which cost ~1 s on a
        # 53k-person page.
        found = {handle: data_to_object(data) for handle, data in rows}
        return [found[handle] for handle in handles if handle in found]

    def _get_objects_one_by_one(
        self, handles: list[str], total_objects: int = 0
    ) -> list[GrampsObject]:
        # `total_objects` unused: same signature as `get_objects_from_handles`,
        # so tests can swap one for the other
        objects = []
        for handle in handles:
            try:
                obj = self.get_object_from_handle(handle)
            except HandleError:
                # object was deleted after the handles were fetched
                continue
            if obj is not None:
                # None: no longer included by a proxy database
                objects.append(obj)
        return objects

    def _parse_object(self) -> GrampsObject:
        """Parse the object."""
        obj_dict = request.json
        if obj_dict is None:
            abort_with_message(400, "Empty object")
        if "_class" not in obj_dict:
            obj_dict["_class"] = self.gramps_class_name
        elif obj_dict["_class"] != self.gramps_class_name:
            abort_with_message(400, "Wrong object type")
        try:
            obj_dict = fix_object_dict(obj_dict)
            validate_object_dict(obj_dict)
        except ValueError as exc:
            abort_with_message(400, f"Error while processing object: {exc}")
        return gramps_object_from_dict(obj_dict)

    def has_handle(self, handle: str) -> bool:
        """Check if the handle exists in the database."""
        query_method = self.db_handle.method("has_%s_handle", self.gramps_class_name)
        return query_method(handle)


class GrampsObjectQueryArgs(DateFormatQueryArgs):
    """Query arguments for GET /object/<handle>."""

    backlinks = fields.Boolean(
        load_default=False,
        metadata={
            "description": "If true, include handles of objects referring to this object, grouped by object type."
        },
    )
    extend = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        validate=validate.ContainsOnly(
            choices=[
                "all",
                "citation_list",
                "event_ref_list",
                "family_list",
                "note_list",
                "parent_family_list",
                "person_ref_list",
                "placeref_list",
                "primary_parent_family",
                "place",
                "source_handle",
                "father_handle",
                "mother_handle",
                "media_list",
                "reporef_list",
                "tag_list",
                "backlinks",
                "child_ref_list",
            ]
        ),
        metadata={
            "description": "Comma-delimited list of keys for which to include full records in an 'extended' section. Use 'all' to include everything."
        },
    )
    formats = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of media format keys to include."
        },
    )
    format_options = fields.Str(
        validate=validate.Length(min=1),
        metadata={"description": "Options for media format processing."},
    )
    keys = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of top-level keys to return; all others are omitted."
        },
    )
    locale = fields.Str(
        load_default=None,
        validate=validate.Length(min=1, max=5),
        metadata={
            "description": "Language code of the locale to use where applicable. Must be a valid code from the available translations."
        },
    )
    name_format = fields.Str(
        validate=validate_name_format,
        metadata={
            "description": "Format string for name display (see gramps.gen.display.name for syntax)."
        },
    )
    precision = fields.Integer(
        load_default=3,
        validate=validate.Range(min=1, max=3),
        metadata={
            "description": "Number of significant time components in age/span"
            " strings when profile is used: 1=year only, 2=year+month,"
            " 3=year+month+day."
        },
    )
    profile = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        validate=validate.ContainsOnly(
            choices=[
                "all",
                "self",
                "families",
                "events",
                "age",
                "span",
                "ratings",
                "references",
                "participants",
                "name",
            ]
        ),
        metadata={
            "description": "Comma-delimited list of profile sections to include. 'name': for people, names only, without birth/death and with no further database lookups; combined with other options, or for other objects, it acts like 'self'; 'self': name/sex/birth/death; 'families': family summaries; 'events': event list; 'age': age at events; 'span': elapsed time; 'ratings': citation count and confidence; 'references': referring objects; 'participants': event participants (people and families). Use 'all' for everything."
        },
    )
    skipkeys = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of top-level keys to omit from the response; all others are kept."
        },
    )
    place_hierarchy = fields.Boolean(
        load_default=True,
        metadata={
            "description": "If false, omit parent place hierarchy from the place profile. Only relevant when profile is requested for places."
        },
    )
    soundex = fields.Boolean(
        load_default=False,
        metadata={"description": "If true, include the soundex code for the surname."},
    )
    strip = fields.Boolean(
        load_default=False,
        metadata={
            "description": "If true, strip keys with empty values from the response."
        },
    )


def object_request_body(gramps_class_name: str) -> dict:
    """Build the requestBody doc for a Gramps object mutation endpoint.

    The payload is the object itself, so it is documented by referencing
    the object's already-registered component schema rather than an
    opaque `type: object`. The schema is shared with the response, so it
    also lists the read-only fields (`backlinks`, `extended`, `profile`)
    that the server adds on output and ignores on input.
    """
    return {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "$ref": f"#/components/schemas/{gramps_class_name}",
                }
            }
        },
        "description": (
            f"The {gramps_class_name} object to store. The `_class` field is "
            f"optional; if present it must be `{gramps_class_name}`."
        ),
    }


class GrampsObjectResource(GrampsObjectResourceHelper, Resource):
    """Resource for a single object."""

    @api_blueprint.response(200, Schema())
    @api_blueprint.arguments(GrampsObjectQueryArgs, location="query")
    @request_cache_decorator
    def get(self, args: dict, handle: str) -> ResponseReturnValue:
        """Get the object."""
        try:
            obj = self.get_object_from_handle(handle)
        except HandleError:
            abort(404)
        if obj is None:
            # the private proxy returns None for private objects
            abort(404)
        locale = get_locale_for_language(
            args["locale"], default=True, date_format=args["date_format"]
        )
        is_plain = not (set(request.args) - {"jwt"})
        etag = hash_object(obj) if is_plain else None
        return self.response(
            200,
            self.full_object(obj, args, locale=locale),
            args,
            etag=etag,
        )

    def delete(self, handle: str) -> ResponseReturnValue:
        """Delete the object."""
        require_permissions([PERM_DEL_OBJ])
        try:
            self.get_object_from_handle(handle)
        except HandleError:
            abort(404)
        trans_dict = delete_object(
            self.db_handle_writable, handle, self.gramps_class_name
        )
        tree = get_tree_from_jwt_or_fail()
        # update usage
        if self.gramps_class_name == "Person":
            update_usage_people()
        elif self.gramps_class_name == "Media":
            run_task(update_media_usage_task, tree=tree, user_id=get_jwt_identity())
        # update search indices
        trans_dict_to_reindex = remove_deleted_from_search_indices(tree, trans_dict)
        if trans_dict_to_reindex:
            run_task(
                update_search_indices_from_transaction,
                trans_dict=trans_dict_to_reindex,
                tree=tree,
                user_id=get_jwt_identity(),
            )
        return self.response(200, trans_dict, total_items=len(trans_dict))

    def put(self, handle: str) -> ResponseReturnValue:
        """Modify an existing object."""
        require_permissions([PERM_EDIT_OBJ])
        try:
            obj_old = self.get_object_from_handle(handle)
        except HandleError:
            abort(404)
        get_etag = hash_object(obj_old)
        for etag in request.if_match:
            if etag != get_etag:
                abort_with_message(412, "Resource does not match provided ETag")
        obj = self._parse_object()
        if not obj:
            abort_with_message(400, "Empty object")
        db_handle = self.db_handle_writable
        with DbTxn(f"Edit {self.gramps_class_name}", db_handle) as trans:
            try:
                update_object(db_handle, obj, trans)
            except ValueError:
                abort_with_message(400, "Error while updating object")
            trans_dict = transaction_to_json(trans)
        # update search index
        tree = get_tree_from_jwt_or_fail()
        user_id = get_jwt_identity()
        run_task(
            update_search_indices_from_transaction,
            trans_dict=trans_dict,
            tree=tree,
            user_id=user_id,
        )
        return self.response(200, trans_dict, total_items=len(trans_dict))


class GrampsObjectsQueryArgs(DateFormatQueryArgs):
    """Query arguments for GET /objects/."""

    backlinks = fields.Boolean(
        load_default=False,
        metadata={
            "description": "If true, include handles of objects referring to this object, grouped by object type."
        },
    )
    dates = fields.Str(
        load_default=None,
        validate=validate.Regexp(
            r"^([0-9]+|\*)/([1-9]|1[0-2]|\*)/([1-9]|1[0-9]|2[0-9]|3[0-1]|\*)$|"
            r"^-[0-9]+/([1-9]|1[0-2])/([1-9]|1[0-9]|2[0-9]|3[0-1])$|"
            r"^[0-9]+/([1-9]|1[0-2])/([1-9]|1[0-9]|2[0-9]|3[0-1])-$|"
            r"^[0-9]+/([1-9]|1[0-2])/([1-9]|1[0-9]|2[0-9]|3[0-1])-"
            r"[0-9]+/([1-9]|1[0-2])/([1-9]|1[0-9]|2[0-9]|3[0-1])$"
        ),
        metadata={
            "description": "Date range filter. Formats: '-y/m/d' (before), 'y/m/d-' (after), 'y/m/d-y/m/d' (range). Components may use '*' as wildcard."
        },
    )
    extend = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        validate=validate.ContainsOnly(
            choices=[
                "all",
                "citation_list",
                "event_ref_list",
                "family_list",
                "note_list",
                "parent_family_list",
                "person_ref_list",
                "placeref_list",
                "primary_parent_family",
                "place",
                "source_handle",
                "father_handle",
                "mother_handle",
                "media_list",
                "reporef_list",
                "tag_list",
                "backlinks",
                "child_ref_list",
            ]
        ),
        metadata={
            "description": "Comma-delimited list of keys for which to include full records in an 'extended' section. Use 'all' to include everything."
        },
    )
    filter = fields.Str(
        validate=validate.Length(min=1),
        metadata={"description": "Name of an existing custom filter to apply."},
    )
    formats = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of media format keys to include."
        },
    )
    format_options = fields.Str(
        validate=validate.Length(min=1),
        metadata={"description": "Options for media format processing."},
    )
    gramps_id = fields.Str(
        validate=validate.Length(min=1),
        metadata={
            "description": "An alternate user-managed Gramps identifier. If provided, returns only the matching object."
        },
    )
    handles = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of handles to fetch. If provided, returns only the matching objects (non-existing handles are silently skipped)."
        },
    )
    keys = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of top-level keys to return; all others are omitted."
        },
    )
    locale = fields.Str(
        load_default=None,
        validate=validate.Length(min=1, max=5),
        metadata={
            "description": "Language code of the locale to use where applicable. Must be a valid code from the available translations."
        },
    )
    page = fields.Integer(
        load_default=0,
        validate=validate.Range(min=1),
        metadata={
            "description": "Page number of the result subset to return. If omitted together with `pagesize`, all results are returned; if only `pagesize` is given, the first page is returned."
        },
    )
    # No load_default: post_load must see whether the client sent a pagesize.
    # The default is applied there and documented via metadata for OpenAPI.
    pagesize = fields.Integer(
        validate=validate.Range(min=1),
        metadata={
            "default": DEFAULT_PAGESIZE,
            "description": "Number of items per page. Without `page`, selects the first page.",
        },
    )
    precision = fields.Integer(
        load_default=3,
        validate=validate.Range(min=1, max=3),
        metadata={
            "description": "Number of significant time components in age/span"
            " strings when profile is used: 1=year only, 2=year+month,"
            " 3=year+month+day."
        },
    )
    profile = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        validate=validate.ContainsOnly(
            choices=[
                "all",
                "self",
                "families",
                "events",
                "age",
                "span",
                "ratings",
                "references",
                "participants",
                "name",
            ]
        ),
        metadata={
            "description": "Comma-delimited list of profile sections to include. 'name': for people, names only, without birth/death and with no further database lookups; combined with other options, or for other objects, it acts like 'self'; 'self': name/sex/birth/death; 'families': family summaries; 'events': event list; 'age': age at events; 'span': elapsed time; 'ratings': citation count and confidence; 'references': referring objects; 'participants': event participants (people and families). Use 'all' for everything."
        },
    )
    rules = fields.Str(
        validate=validate.Length(min=1),
        metadata={
            "description": 'Inline filter expression as JSON: {"function": "and"|"or"|"one", "invert": bool, "rules": [{"name": str, "values": [...], "regex": bool}]}.'
        },
    )
    skipkeys = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited list of top-level keys to omit from the response; all others are kept."
        },
    )
    sort = fields.DelimitedList(
        fields.Str(validate=validate.Length(min=1)),
        metadata={
            "description": "Comma-delimited sort keys, prefix with '-' for descending. Available keys: birth, change, death, gender, gramps_id, name, private, soundex, surname."
        },
    )
    place_hierarchy = fields.Boolean(
        load_default=True,
        metadata={
            "description": "If false, omit parent place hierarchy from the place profile. Only relevant when profile is requested for places."
        },
    )
    soundex = fields.Boolean(
        load_default=False,
        metadata={"description": "If true, include the soundex code for the surname."},
    )
    strip = fields.Boolean(
        load_default=False,
        metadata={
            "description": "If true, strip keys with empty values from the response."
        },
    )
    filemissing = fields.Boolean(
        load_default=False,
        metadata={
            "description": "If true, return only media objects whose file is missing from storage (media endpoint only)."
        },
    )
    name_format = fields.Str(
        validate=validate_name_format,
        metadata={
            "description": "Format string for name display (see gramps.gen.display.name for syntax)."
        },
    )

    @post_load
    def select_first_page_for_bare_pagesize(self, data: dict, **kwargs) -> dict:
        """Treat `pagesize` without `page` as a request for the first page.

        Why: `page` defaults to 0 ("everything"), so `?pagesize=1` used to be
        silently ignored and returned the whole table. On a 53k-person tree
        that is 81 MB of JSON and ~10-40 s, on every backend. A client that
        names a page size clearly wants a page. Clients that want everything
        either omit both parameters (unchanged) or send a pagesize larger than
        the table; `GrampsObjectsResource` keeps serving those unpaged.
        """
        if "pagesize" not in data:
            data["pagesize"] = DEFAULT_PAGESIZE
        elif data["page"] == 0:
            data["page"] = 1
            data["page_implied"] = True
        return data


class GrampsObjectsResource(GrampsObjectResourceHelper, Resource):
    """Resource for multiple objects."""

    def _page_covers_table(self, pagesize: int) -> bool:
        """Whether one page of `pagesize` objects holds the whole (visible) table."""
        objects_name = GRAMPS_OBJECT_PLURAL[self.gramps_class_name]
        count_method = self.db_handle.method("get_number_of_%s", objects_name)
        return count_method is not None and pagesize >= count_method()

    @api_blueprint.response(200, Schema(many=True))
    @api_blueprint.arguments(GrampsObjectsQueryArgs, location="query")
    @request_cache_decorator
    def get(self, args: dict) -> ResponseReturnValue:
        """Get all objects."""
        locale = get_locale_for_language(
            args["locale"], default=True, date_format=args["date_format"]
        )
        if "gramps_id" in args:
            obj = self.get_object_from_gramps_id(args["gramps_id"])
            if obj is None:
                abort(404)
            return self.response(
                200,
                [self.full_object(obj, args, locale=locale)],
                args,
                total_items=1,
            )

        if "handles" in args:
            objects = []
            for handle in args["handles"]:
                try:
                    obj = self.get_object_from_handle(handle)
                    objects.append(self.full_object(obj, args, locale=locale))
                except HandleError:
                    pass
            return self.response(200, objects, args, total_items=len(objects))

        query_method = self.db_handle.method("get_%s_handles", self.gramps_class_name)
        assert query_method is not None  # type checker
        # not Gramps' database-backed sort order, which sorts by values that
        # may be hidden, e.g. private names
        sort = args.get(
            "sort", ["name"] if self.gramps_class_name == "Tag" else ["gramps_id"]
        )

        # if a single page is requested and no filtering is needed, try to sort
        # the handles without loading all objects to memory
        if args.get("page_implied") and self._page_covers_table(args["pagesize"]):
            # `?pagesize=<huge>` is how clients ask for everything; the paged
            # path reads such a page one object at a time (2x slower on 53k
            # people), so serve it unpaged, exactly as before the fix
            args["page"] = 0
        if args["page"] > 0 and not (
            "filter" in args
            or "rules" in args
            or args["dates"]
            or (self.gramps_class_name == "Media" and args.get("filemissing"))
        ):
            offset = (args["page"] - 1) * args["pagesize"]
            # sort and page in SQL if possible
            page = page_handles_in_sql(
                self.db_handle,
                self.gramps_class_name,
                sort,
                offset,
                args["pagesize"],
                locale=locale,
            )
            if page is None:
                all_handles = query_method()
                if not is_large_share(
                    _page_length(len(all_handles), offset, args["pagesize"]),
                    len(all_handles),
                    OBJECT_SORT_PAGE_SHARE,
                ):
                    # a larger page is read and sorted as whole objects below
                    sorted_handles = sort_handles_by_raw_data(
                        self.db_handle,
                        self.gramps_class_name,
                        all_handles,
                        sort,
                        locale=locale,
                        try_sql=False,
                    )
                    if sorted_handles is not None:
                        page = (
                            sorted_handles[offset : offset + args["pagesize"]],
                            len(sorted_handles),
                        )
            if page is not None:
                page_handles, total_items = page
                objects = [
                    self.full_object(obj, args, locale=locale)
                    for obj in self.get_objects_from_handles(
                        page_handles, total_objects=total_items
                    )
                ]
                return self.response(200, objects, args, total_items=total_items)

        # ordered by handle, so ties are broken like in sort_handles_by_raw_data
        if "filter" in args or "rules" in args:
            # filter the handles before loading objects, so that only the
            # matching objects are loaded (rules evaluated in SQL, like
            # MatchesQuery, load no other object at all)
            handles = sorted(query_method())
            matching = set(
                apply_filter(self.db_handle, args, self.gramps_class_name, handles)
            )
            objects = self.get_objects_from_handles(
                [handle for handle in handles if handle in matching],
                total_objects=len(handles),
            )
        else:
            # load all objects to memory
            objects_name = GRAMPS_OBJECT_PLURAL[self.gramps_class_name]
            iter_objects_method = self.db_handle.method("iter_%s", objects_name)
            assert iter_objects_method is not None  # type checker
            objects = sorted(iter_objects_method(), key=lambda obj: obj.handle)

        if self.gramps_class_name == "Media" and args.get("filemissing"):
            objects = filter_missing_files(objects)

        if args["dates"]:
            objects = self.match_dates(objects, args["dates"])

        objects = self.sort_objects(objects, sort, locale=locale)

        total_items = len(objects)

        if args["page"] > 0:
            offset = (args["page"] - 1) * args["pagesize"]
            objects = objects[offset : offset + args["pagesize"]]

        return self.response(
            200,
            [self.full_object(obj, args, locale=locale) for obj in objects],
            args,
            total_items=total_items,
        )

    @api_blueprint.response(201, Schema(many=True))
    def post(self) -> ResponseReturnValue:
        """Post a new object."""
        require_permissions([PERM_ADD_OBJ])
        # check quota
        if self.gramps_class_name == "Person":
            check_quota_people(to_add=1)
        obj = self._parse_object()
        if not obj:
            abort_with_message(400, "Empty object")
        db_handle = self.db_handle_writable
        with DbTxn(f"New {self.gramps_class_name}", db_handle) as trans:
            try:
                add_object(db_handle, obj, trans, fail_if_exists=True)
            except ValueError:
                abort_with_message(400, "Error while adding object")
            trans_dict = transaction_to_json(trans)
        # update usage
        if self.gramps_class_name == "Person":
            update_usage_people()
        # update search index
        tree = get_tree_from_jwt_or_fail()
        user_id = get_jwt_identity()
        run_task(
            update_search_indices_from_transaction,
            trans_dict=trans_dict,
            tree=tree,
            user_id=user_id,
        )
        return self.response(201, trans_dict, total_items=len(trans_dict))


class GrampsObjectProtectedResource(GrampsObjectResource, ProtectedResource):
    """Resource for a single object, requiring authentication."""


class GrampsObjectsProtectedResource(GrampsObjectsResource, ProtectedResource):
    """Resource for a multiple objects, requiring authentication."""
