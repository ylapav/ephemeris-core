# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Swiss Ephemeris file handles, opened for one unit of work and released after it.

The C library opens its ``.se1`` files per thread and keeps them open until
``swe_close`` is called. Without the release, a long-lived server process that
computes on changing threads runs out of file descriptors.

``swe.close`` and the sidereal mode are library state, and the Swiss Ephemeris is
not designed for concurrent use, so every session also holds a process lock.
"""

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import swisseph as swe

from ephemeris_core.catalog import ASTEROIDS_WITH_FILE, DWARF_PLANETS, asteroid_file_names
from ephemeris_core.config import get_settings

_lock = threading.RLock()

FIXED_STAR_CATALOG = "sefstars.txt"

# The batch operations, in the order the API documents them.
OPERATION_NAMES = (
    "positions", "houses", "sidereal_time", "ayanamsa", "find_longitude",
    "fixed_stars", "eclipses", "rise_set", "stations",
)


@contextmanager
def ephemeris_session() -> Iterator[None]:
    with _lock:
        swe.set_ephe_path(get_settings().ephemeris_path)
        try:
            yield
        finally:
            swe.close()


def ephemeris_files_loaded() -> bool:
    path = get_settings().ephemeris_path
    if not os.path.isdir(path):
        return False
    return any(name.endswith((".se1", ".se2")) for name in os.listdir(path))


def _file_present(number: int) -> bool:
    folder, names = asteroid_file_names(number)
    base = os.path.join(get_settings().ephemeris_path, folder)
    return any(os.path.isfile(os.path.join(base, file_name)) for file_name in names)


def dwarf_planet_file_present(name: str) -> bool:
    return _file_present(DWARF_PLANETS[name])


def asteroid_file_present(name: str) -> bool:
    return _file_present(ASTEROIDS_WITH_FILE[name])


def own_file_missing(body: str) -> bool:
    """True for a body that has a file of its own which this core does not hold."""
    number = {**DWARF_PLANETS, **ASTEROIDS_WITH_FILE}.get(body)
    return number is not None and not _file_present(number)


def fixed_star_catalog_present() -> bool:
    return os.path.isfile(os.path.join(get_settings().ephemeris_path, FIXED_STAR_CATALOG))


def engine_info() -> dict[str, object]:
    return {
        "library": "pyswisseph",
        "library_version": str(getattr(swe, "__version__", "unknown")),
        "ephemeris_files_loaded": ephemeris_files_loaded(),
        # What this core can answer, so a caller can ask only for that.
        "operations": list(OPERATION_NAMES),
        "dwarf_planets": {name: dwarf_planet_file_present(name) for name in DWARF_PLANETS},
        "asteroids": {name: asteroid_file_present(name) for name in ASTEROIDS_WITH_FILE},
        "fixed_stars": fixed_star_catalog_present(),
    }
