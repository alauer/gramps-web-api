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

# Load Pillow's FreeType core before any test module can import Gtk (Gramps'
# exporters and tools pull it in). Gtk loaded first binds the system
# FreeType/HarfBuzz ahead of the copies bundled with Pillow, and Pillow's
# text layout then goes wrong for the rest of the process: test_ocr renders
# a near-blank image and Tesseract reads an empty page.
from PIL import ImageFont  # noqa: F401  # pylint: disable=unused-import

# Configuration from the environment, such as the dev container's, would
# override the config each test sets up, so tests must never see it.
for _key in [key for key in os.environ if key.startswith("GRAMPSWEB_")]:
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
