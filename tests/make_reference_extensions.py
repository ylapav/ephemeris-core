# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Writes the ``extensions`` key of every case in ``reference_values.json``.

The values for the routes added in version 1.1 (fixed stars, eclipses, rising and
setting, stations, dwarf planets) are calculated here with the library called
directly, never through the core's code, and where the core searches, by a
different method:

- rising and setting: the altitude of the body, from topocentric equatorial
  coordinates and ``azalt``, bisected to its horizon (the core asks the library's
  ``rise_trans``);
- stations: the zero of the longitude's numerical derivative, from positions
  without the library's speed (the core bisects the library's speed);
- fixed stars, eclipses and dwarf planets: the library's own functions, as the
  values the core must pass on.

The earlier keys of each case are left exactly as they were.

Usage, from the repository root:

    python tests/make_reference_extensions.py [--dwarf-ephe DIR]

``--dwarf-ephe`` names a directory holding the planet files and the dwarf planet
files (``ast*/``). Without it, the dwarf planet values are kept as they are.
"""

import argparse
import json
import math
from pathlib import Path

import swisseph as swe

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "tests" / "reference_values.json"
EPHE = str(ROOT / "ephe")

F = swe.FLG_SWIEPH
STARS = ["Aldebaran", "Regulus", "Antares", "Fomalhaut", "Algol", "Sirius", "Spica"]
STATION_BODIES = {"mercury": swe.MERCURY, "saturn": swe.SATURN, "pluto": swe.PLUTO, "chiron": swe.CHIRON}
STATION_DAYS = 400
RISE_SET_DAYS = 3
RISE_SET = {"geometric": {"sun": swe.SUN, "moon": swe.MOON, "mars": swe.MARS},
            "almanac": {"sun": swe.SUN, "moon": swe.MOON}}
PRESSURE, TEMPERATURE = 1013.25, 10.0
LAPSE_RATE = 0.0065  # kelvin per metre
DWARF_PLANETS = {"eris": 136199, "sedna": 90377, "haumea": 136108, "makemake": 136472, "quaoar": 50000,
                 "orcus": 90482, "ixion": 28978}
# Mean radii in km for the apparent semidiameter at the almanac horizon.
RADIUS_KM = {swe.SUN: 696_000.0, swe.MOON: 1737.4}
AU_KM = 149_597_870.7


def bisect(function, low, high, precision=1e-8):
    f_low = function(low)
    while high - low > precision:
        middle = (low + high) / 2
        f_middle = function(middle)
        if (f_middle > 0) == (f_low > 0):
            low, f_low = middle, f_middle
        else:
            high = middle
    return (low + high) / 2


def fixed_stars(jd):
    stars = []
    for name in STARS:
        ecl, catalog_name, _ = swe.fixstar2_ut(name, jd, F | swe.FLG_SPEED)
        equ, _, _ = swe.fixstar2_ut(name, jd, F | swe.FLG_SPEED | swe.FLG_EQUATORIAL)
        magnitude = swe.fixstar2_mag(name)
        magnitude = magnitude[0] if isinstance(magnitude, tuple) else magnitude
        stars.append({"name": name, "catalog_name": catalog_name, "longitude": ecl[0], "latitude": ecl[1],
                      "declination": equ[1], "right_ascension": equ[0], "magnitude": magnitude})
    return stars


def eclipse_type(flags, solar):
    if flags & swe.ECL_ANNULAR_TOTAL:
        return "hybrid"
    if flags & swe.ECL_TOTAL:
        return "total"
    if solar and flags & swe.ECL_ANNULAR:
        return "annular"
    if flags & swe.ECL_PARTIAL:
        return "partial"
    return "penumbral"


def eclipses(jd):
    result = {}
    for kind in ("solar", "lunar"):
        result[kind] = {}
        for direction in ("next", "previous"):
            backward = direction == "previous"
            if kind == "solar":
                flags, times = swe.sol_eclipse_when_glob(jd, F, 0, backward)
            else:
                flags, times = swe.lun_eclipse_when(jd, F, 0, backward)
            body = swe.SUN if kind == "solar" else swe.MOON
            item = {"jd_ut": times[0], "type": eclipse_type(flags, kind == "solar"),
                    "longitude": swe.calc_ut(times[0], body, F | swe.FLG_SPEED)[0][0]}
            if kind == "solar":
                _, geopos, _ = swe.sol_eclipse_where(times[0], F)
                item["central"] = bool(flags & swe.ECL_CENTRAL)
                item["geographic_longitude"], item["geographic_latitude"] = geopos[0], geopos[1]
            result[kind][direction] = item
    return result


def altitude_function(body, latitude, longitude, horizon):
    """Altitude of the event point above the horizon: disc centre, or apparent upper limb."""
    geopos = (longitude, latitude, 0.0)
    swe.set_topo(*geopos)

    def altitude(jd):
        ra, dec, distance = swe.calc_ut(jd, body, F | swe.FLG_EQUATORIAL | swe.FLG_TOPOCTR)[0][:3]
        true_altitude = swe.azalt(jd, swe.EQU2HOR, geopos, 0, 0, (ra, dec, distance))[1]
        if horizon == "geometric":
            return true_altitude
        semidiameter = math.degrees(math.asin(RADIUS_KM[body] / (distance * AU_KM)))
        # The refraction model with the standard lapse rate, as for an almanac.
        apparent = swe.refrac_extended(true_altitude + semidiameter, 0.0, PRESSURE, TEMPERATURE, LAPSE_RATE,
                                       swe.TRUE_TO_APP)
        return apparent[0] if isinstance(apparent, tuple) else apparent

    return altitude


def rise_set(jd, latitude, longitude):
    """Every crossing of the horizon and of the upper meridian, sampled every 10 minutes and bisected."""
    step = 10 / 1440
    result = {}
    for horizon, bodies in RISE_SET.items():
        result[horizon] = {}
        for name, body in bodies.items():
            altitude = altitude_function(body, latitude, longitude, horizon)
            geopos = (longitude, latitude, 0.0)

            def hour_angle(moment, body=body, geopos=geopos):
                ra = swe.calc_ut(moment, body, F | swe.FLG_EQUATORIAL | swe.FLG_TOPOCTR)[0][0]
                local_sidereal = swe.sidtime(moment) * 15 + geopos[0]
                return (local_sidereal - ra + 180) % 360 - 180

            events = {"rise": [], "set": [], "transit": []}
            moment, a = jd, altitude(jd)
            h = hour_angle(jd)
            while moment < jd + RISE_SET_DAYS:
                following = moment + step
                b, g = altitude(following), hour_angle(following)
                if (a > 0) != (b > 0):
                    events["rise" if b > 0 else "set"].append(bisect(altitude, moment, following))
                if h < 0 <= g and g - h < 90:
                    events["transit"].append(bisect(hour_angle, moment, following))
                moment, a, h = following, b, g
            result[horizon][name] = events
    swe.set_topo(0, 0, 0)
    return result


def stations(jd):
    """The turning points of the longitude itself: no speed, no derivative.

    Daily longitudes show the day on which the motion reverses. The turning point
    is then the vertex of the parabola through three longitudes around it, taken
    again around each new estimate with a narrower spacing.
    """
    result = {}
    for name, body in STATION_BODIES.items():
        def longitude(moment, body=body):
            return swe.calc_ut(moment, body, F)[0][0]

        def step(a, b):
            return (b - a + 180) % 360 - 180

        days = [jd + day for day in range(-1, STATION_DAYS + 2)]
        values = [longitude(day) for day in days]
        found = []
        for index in range(1, len(days) - 1):
            before, after = step(values[index - 1], values[index]), step(values[index], values[index + 1])
            if (before > 0) == (after > 0):
                continue
            estimate = days[index]
            for spacing in (0.5, 0.1, 0.02, 0.005):
                middle = longitude(estimate)
                left = middle + step(middle, longitude(estimate - spacing))
                right = middle + step(middle, longitude(estimate + spacing))
                estimate += spacing * (left - right) / (2 * (left - 2 * middle + right))
            if jd < estimate < jd + STATION_DAYS:
                found.append({"jd_ut": estimate, "kind": "retrograde" if before > 0 else "direct",
                              "longitude": longitude(estimate)})
        result[name] = found
    return result


def dwarf_planets(jd, path):
    swe.set_ephe_path(path)
    result = {}
    for name, number in DWARF_PLANETS.items():
        values, _ = swe.calc_ut(jd, swe.AST_OFFSET + number, F | swe.FLG_SPEED)
        result[name] = list(values)
    swe.close()
    swe.set_ephe_path(EPHE)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dwarf-ephe")
    arguments = parser.parse_args()
    cases = json.loads(REFERENCE.read_text(encoding="utf-8"))
    swe.set_ephe_path(EPHE)
    for case in cases:
        jd = case["jd_ut"]
        previous = case.get("extensions", {})
        extensions = {
            "fixed_stars": fixed_stars(jd),
            "eclipses": eclipses(jd),
            "rise_set": rise_set(jd, case["latitude"], case["longitude"]),
            "stations": stations(jd),
        }
        if arguments.dwarf_ephe:
            extensions["dwarf_planets"] = dwarf_planets(jd, arguments.dwarf_ephe)
        elif "dwarf_planets" in previous:
            extensions["dwarf_planets"] = previous["dwarf_planets"]
        case["extensions"] = extensions
        swe.close()
    with REFERENCE.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(cases, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
