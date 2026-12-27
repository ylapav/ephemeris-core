# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Names accepted by the API, mapped to Swiss Ephemeris constants."""

import swisseph as swe

# Dwarf planets, by their minor planet number. The library reads each from its own
# file under ``ephe/ast<number // 1000>/``; those files are not shipped with the
# core's planet files, so a body whose file is missing is refused by name
# (``EPHEMERIS_FILE_MISSING``), and ``/health`` says which ones are present.
DWARF_PLANETS: dict[str, int] = {
    "eris": 136199,
    "sedna": 90377,
    "haumea": 136108,
    "makemake": 136472,
    "quaoar": 50000,
    "orcus": 90482,
    "ixion": 28978,
}

# Asteroids and centaurs that have a file of their own too. Their short files
# (``...s.se1``) cover 1500 to 2099 or a little past it; outside them the library
# refuses the body, and nothing is guessed.
ASTEROIDS_WITH_FILE: dict[str, int] = {"psyche": 16, "eros": 433, "nessus": 7066, "chariklo": 10199}

BODIES: dict[str, int] = {
    "sun": swe.SUN,
    "moon": swe.MOON,
    "mercury": swe.MERCURY,
    "venus": swe.VENUS,
    "mars": swe.MARS,
    "jupiter": swe.JUPITER,
    "saturn": swe.SATURN,
    "uranus": swe.URANUS,
    "neptune": swe.NEPTUNE,
    "pluto": swe.PLUTO,
    "mean_node": swe.MEAN_NODE,
    "true_node": swe.TRUE_NODE,
    "mean_apogee": swe.MEAN_APOG,  # "mean Lilith"
    "osculating_apogee": swe.OSCU_APOG,
    "chiron": swe.CHIRON,
    "pholus": swe.PHOLUS,
    "ceres": swe.CERES,
    "pallas": swe.PALLAS,
    "juno": swe.JUNO,
    "vesta": swe.VESTA,
    **{name: swe.AST_OFFSET + number for name, number in DWARF_PLANETS.items()},
    **{name: swe.AST_OFFSET + number for name, number in ASTEROIDS_WITH_FILE.items()},
}


def asteroid_file_names(number: int) -> tuple[str, list[str]]:
    """The folder and the file names the library looks for, long file first.

    Numbers up to 99999 are written ``se01234.se1``; larger ones ``s136199.se1``.
    The short file (``...s.se1``) covers fewer years.
    """
    stem = f"se{number:05d}" if number <= 99999 else f"s{number}"
    return f"ast{number // 1000}", [f"{stem}.se1", f"{stem}s.se1"]


# Bodies whose stations are searched. The Sun, the Moon, the mean node and the
# mean apogee never station; the true node and the osculating apogee change
# direction several times a month, which a one-day scan would miss.
STATION_BODIES = [
    "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto",
    "chiron", "pholus", "ceres", "pallas", "juno", "vesta", *DWARF_PLANETS,
]

# Bodies whose rising, setting and meridian transit are searched.
RISE_SET_BODIES = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"]

HOUSE_SYSTEMS: dict[str, bytes] = {
    "placidus": b"P",
    "koch": b"K",
    "porphyry": b"O",
    "regiomontanus": b"R",
    "campanus": b"C",
    "equal": b"A",
    "whole_sign": b"W",
}

# Quadrant systems that are not defined inside the polar circles.
POLAR_LIMITED_SYSTEMS = {"placidus", "koch"}

AYANAMSAS: dict[str, int] = {
    "fagan_bradley": swe.SIDM_FAGAN_BRADLEY,
    "lahiri": swe.SIDM_LAHIRI,
    "deluce": swe.SIDM_DELUCE,
    "raman": swe.SIDM_RAMAN,
    "krishnamurti": swe.SIDM_KRISHNAMURTI,
    "yukteshwar": swe.SIDM_YUKTESHWAR,
}
