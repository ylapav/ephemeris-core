# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Names accepted by the API, mapped to Swiss Ephemeris constants."""

import swisseph as swe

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
}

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
