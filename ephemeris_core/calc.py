# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""The calculations. Every function here must run inside ``ephemeris_session``."""

from datetime import UTC

import swisseph as swe

from ephemeris_core.catalog import AYANAMSAS, BODIES, DWARF_PLANETS, HOUSE_SYSTEMS, POLAR_LIMITED_SYSTEMS
from ephemeris_core.errors import CoreError
from ephemeris_core.schemas import (
    MAX_RISE_SET_DAYS,
    MAX_STATION_DAYS,
    AyanamsaRequest,
    EclipsesRequest,
    FindLongitudeRequest,
    FixedStarsRequest,
    HousesRequest,
    PositionsRequest,
    RiseSetRequest,
    SiderealTimeRequest,
    StationsRequest,
    TimeSpec,
    ZodiacSettings,
)
from ephemeris_core.session import dwarf_planet_file_present, fixed_star_catalog_present

BASE_FLAGS = swe.FLG_SWIEPH | swe.FLG_SPEED


def julian_day(time: TimeSpec) -> float:
    if time.jd_ut is not None:
        return float(time.jd_ut)
    assert time.utc is not None
    try:
        utc = time.utc.astimezone(UTC)
    except (OverflowError, ValueError) as exc:
        raise CoreError("TIME_OUT_OF_RANGE", "Time is outside the supported calendar range") from exc
    decimal_hour = utc.hour + utc.minute / 60 + utc.second / 3600 + utc.microsecond / 3_600_000_000
    return float(swe.julday(utc.year, utc.month, utc.day, decimal_hour, swe.GREG_CAL))


def zodiac_flags(settings: ZodiacSettings) -> int:
    if settings.zodiac == "sidereal":
        swe.set_sid_mode(AYANAMSAS[settings.ayanamsa])
        return swe.FLG_SIDEREAL
    return 0


def calc_body(jd_ut: float, body: str, flags: int) -> tuple[list[float], int]:
    if body in DWARF_PLANETS and not dwarf_planet_file_present(body):
        raise CoreError(
            "EPHEMERIS_FILE_MISSING",
            f"The ephemeris file for {body} is not installed in this core",
            {"body": body, "jd_ut": jd_ut},
        )
    try:
        values, returned_flags = swe.calc_ut(jd_ut, BODIES[body], flags)
    except Exception as exc:  # the binding raises broad exceptions
        raise CoreError(
            "EPHEMERIS_CALCULATION_FAILED",
            f"Calculation failed for {body}",
            {"body": body, "jd_ut": jd_ut},
        ) from exc
    return [float(value) for value in values], returned_flags


def body_position(jd_ut: float, body: str, flags: int, equatorial: bool) -> dict[str, object]:
    values, returned_flags = calc_body(jd_ut, body, BASE_FLAGS | flags)
    position: dict[str, object] = {
        "longitude": values[0],
        "latitude": values[1],
        "distance": values[2],
        "speed_longitude": values[3],
        "speed_latitude": values[4],
        "speed_distance": values[5],
        # The library silently falls back to the built-in Moshier model for some
        # bodies outside the data files; say which one produced the numbers.
        "ephemeris": "swieph" if returned_flags & swe.FLG_SWIEPH else "moshier",
    }
    if equatorial:
        equ, _ = calc_body(jd_ut, body, BASE_FLAGS | flags | swe.FLG_EQUATORIAL)
        position["right_ascension"] = equ[0]
        position["declination"] = equ[1]
    return position


def positions_at(jd_ut: float, bodies: list[str], flags: int, equatorial: bool = False) -> dict[str, object]:
    return {"jd_ut": jd_ut, "bodies": {body: body_position(jd_ut, body, flags, equatorial) for body in bodies}}


def positions(request: PositionsRequest) -> dict[str, object]:
    results = []
    for time in request.times:
        jd_ut = julian_day(time)
        flags = zodiac_flags(request)
        results.append(positions_at(jd_ut, request.bodies, flags, request.equatorial))
    return {"results": results}


def houses(request: HousesRequest) -> dict[str, object]:
    jd_ut = julian_day(request.time)
    flags = zodiac_flags(request)
    code = HOUSE_SYSTEMS[request.system]
    try:
        if flags:
            cusps, angles = swe.houses_ex(jd_ut, request.latitude, request.longitude, code, flags)
        else:
            cusps, angles = swe.houses_ex(jd_ut, request.latitude, request.longitude, code)
    except Exception as exc:  # the binding raises broad exceptions
        polar = request.system in POLAR_LIMITED_SYSTEMS and abs(request.latitude) >= 66
        raise CoreError(
            "HOUSES_UNDEFINED_AT_LATITUDE" if polar else "HOUSE_CALCULATION_FAILED",
            f"House calculation failed for system {request.system}",
            {"system": request.system, "latitude": request.latitude, "jd_ut": jd_ut},
        ) from exc
    return {
        "jd_ut": jd_ut,
        "system": request.system,
        "cusps": [float(cusp) for cusp in cusps[:12]],
        "ascendant": float(angles[0]),
        "midheaven": float(angles[1]),
        "armc": float(angles[2]),
        "vertex": float(angles[3]),
    }


def sidereal_time(request: SiderealTimeRequest) -> dict[str, object]:
    jd_ut = julian_day(request.time)
    try:
        hours = float(swe.sidtime(jd_ut))
    except Exception as exc:
        raise CoreError("SIDEREAL_TIME_FAILED", "Sidereal time calculation failed", {"jd_ut": jd_ut}) from exc
    return {"jd_ut": jd_ut, "greenwich_sidereal_hours": hours, "greenwich_sidereal_degrees": (hours * 15) % 360.0}


def ayanamsa(request: AyanamsaRequest) -> dict[str, object]:
    swe.set_sid_mode(AYANAMSAS[request.mode])
    try:
        value = float(swe.get_ayanamsa_ut(request.jd_ut))
    except Exception as exc:
        raise CoreError("AYANAMSA_FAILED", "Ayanamsa calculation failed", {"jd_ut": request.jd_ut}) from exc
    return {"jd_ut": request.jd_ut, "mode": request.mode, "value_degrees": value}


def unwrap_near(longitude: float, target: float) -> float:
    value = longitude
    while value - target > 180:
        value -= 360
    while target - value > 180:
        value += 360
    return value


def find_longitude(request: FindLongitudeRequest) -> dict[str, object]:
    low = julian_day(request.start)
    high = julian_day(request.end)
    if not low < high:
        raise CoreError("INVALID_TIME_RANGE", "end must be later than start")
    flags = zodiac_flags(request)
    target = request.target_longitude

    def value_at(jd_ut: float) -> float:
        values, _ = calc_body(jd_ut, request.body, BASE_FLAGS | flags)
        return unwrap_near(values[0] % 360.0, target)

    direction = 0
    for _ in range(request.max_attempts):
        low_value = value_at(low)
        high_value = value_at(high)
        if low_value <= target <= high_value and high_value - low_value < 180:
            direction = 1
            break
        if high_value <= target <= low_value and low_value - high_value < 180:
            direction = -1
            break
        low -= request.expand_days
        high += request.expand_days
    if not direction:
        raise CoreError(
            "NO_CROSSING_IN_RANGE",
            "The body does not cross the target longitude inside the time range",
            {"body": request.body, "target_longitude": target},
        )

    for _ in range(request.iterations):
        mid = (low + high) / 2
        if (value_at(mid) - target) * direction < 0:
            low = mid
        else:
            high = mid
    found = (low + high) / 2
    longitude = calc_body(found, request.body, BASE_FLAGS | flags)[0][0]
    # A range in which the body moves more than 180 degrees can look bracketed while
    # the bisection closes in on the opposite point of the circle. Never report that.
    if abs(unwrap_near(longitude % 360.0, target) - target) > 90:
        raise CoreError(
            "NO_CROSSING_IN_RANGE",
            "The range does not isolate a crossing of the target longitude; use a narrower range",
            {"body": request.body, "target_longitude": target},
        )

    result: dict[str, object] = {
        "jd_ut": found,
        "body": request.body,
        "target_longitude": target,
        "longitude": longitude,
    }
    if request.report_bodies:
        result["positions"] = positions_at(found, request.report_bodies, flags)["bodies"]
    return result


def ephemeris_used(returned_flags: int) -> str:
    return "swieph" if returned_flags & swe.FLG_SWIEPH else "moshier"


def time_range(start: TimeSpec, end: TimeSpec, limit_days: float) -> tuple[float, float]:
    low, high = julian_day(start), julian_day(end)
    if not low < high:
        raise CoreError("INVALID_TIME_RANGE", "end must be later than start")
    if high - low > limit_days:
        raise CoreError("INVALID_TIME_RANGE", f"the range may span at most {limit_days:g} days",
                        {"days": high - low, "limit_days": limit_days})
    return low, high


def fixed_stars(request: FixedStarsRequest) -> dict[str, object]:
    flags = BASE_FLAGS | zodiac_flags(request)
    if not fixed_star_catalog_present():
        raise CoreError("FIXED_STAR_CATALOG_MISSING", "The fixed star catalogue is not installed in this core")
    return {"results": [fixed_stars_at(julian_day(time), request.stars, flags) for time in request.times]}


def fixed_stars_at(jd_ut: float, names: list[str], flags: int) -> dict[str, object]:
    stars = []
    for name in names:
        try:
            magnitude = swe.fixstar2_mag(name)
        except Exception as exc:  # the binding raises broad exceptions
            raise CoreError("FIXED_STAR_NOT_FOUND", f"No star named {name} in the catalogue", {"star": name}) from exc
        try:
            ecliptic, catalog_name, returned_flags = swe.fixstar2_ut(name, jd_ut, flags)
            equatorial, _, _ = swe.fixstar2_ut(name, jd_ut, flags | swe.FLG_EQUATORIAL)
        except Exception as exc:
            raise CoreError("EPHEMERIS_CALCULATION_FAILED", f"Calculation failed for star {name}",
                            {"star": name, "jd_ut": jd_ut}) from exc
        # Older bindings return the magnitude alone, newer ones with the catalogue name.
        if isinstance(magnitude, tuple):
            magnitude = magnitude[0]
        stars.append({
            "name": name,
            "catalog_name": catalog_name,
            "longitude": float(ecliptic[0]),
            "latitude": float(ecliptic[1]),
            "distance": float(ecliptic[2]),
            "speed_longitude": float(ecliptic[3]),
            "right_ascension": float(equatorial[0]),
            "declination": float(equatorial[1]),
            "magnitude": float(magnitude),
            "ephemeris": ephemeris_used(returned_flags),
        })
    return {"jd_ut": jd_ut, "stars": stars}


def eclipse_type(flags: int, solar: bool) -> str:
    """The type of an eclipse, from the library's flags. A hybrid is annular along part of its path."""
    if flags & swe.ECL_ANNULAR_TOTAL:
        return "hybrid"
    if flags & swe.ECL_TOTAL:
        return "total"
    if solar and flags & swe.ECL_ANNULAR:
        return "annular"
    if flags & swe.ECL_PARTIAL:
        return "partial"
    if flags & swe.ECL_PENUMBRAL:
        return "penumbral"
    raise CoreError("ECLIPSE_SEARCH_FAILED", "The library returned an eclipse without a type", {"flags": flags})


def one_eclipse(jd_ut: float, solar: bool, backward: bool, flags: int) -> dict[str, object]:
    try:
        if solar:
            found, times = swe.sol_eclipse_when_glob(jd_ut, swe.FLG_SWIEPH, 0, backward)
        else:
            found, times = swe.lun_eclipse_when(jd_ut, swe.FLG_SWIEPH, 0, backward)
    except Exception as exc:  # the binding raises broad exceptions
        raise CoreError("ECLIPSE_SEARCH_FAILED", "Eclipse search failed",
                        {"kind": "solar" if solar else "lunar", "jd_ut": jd_ut}) from exc
    maximum = float(times[0])
    # The degree of the eclipse: the Sun's longitude at a solar eclipse, the Moon's at a lunar one.
    body = "sun" if solar else "moon"
    values, returned_flags = calc_body(maximum, body, BASE_FLAGS | flags)
    eclipse: dict[str, object] = {
        "jd_ut": maximum,
        "type": eclipse_type(found, solar),
        "body": body,
        "longitude": values[0],
        "ephemeris": ephemeris_used(returned_flags),
    }
    if solar:
        eclipse["central"] = bool(found & swe.ECL_CENTRAL)
        try:
            _, geopos, _ = swe.sol_eclipse_where(maximum, swe.FLG_SWIEPH)
        except Exception as exc:
            raise CoreError("ECLIPSE_SEARCH_FAILED", "Eclipse location failed", {"jd_ut": maximum}) from exc
        # Where on Earth the eclipse is greatest (on the limb of the Earth for a non-central one).
        eclipse["geographic_longitude"] = float(geopos[0])
        eclipse["geographic_latitude"] = float(geopos[1])
    return eclipse


def eclipses(request: EclipsesRequest) -> dict[str, object]:
    jd_ut = julian_day(request.time)
    flags = zodiac_flags(request)
    result: dict[str, object] = {"jd_ut": jd_ut}
    for kind in request.kinds:
        result[kind] = {
            direction: one_eclipse(jd_ut, kind == "solar", direction == "previous", flags)
            for direction in request.directions
        }
    return result


RISE_SET_EVENTS = {"rise": swe.CALC_RISE, "set": swe.CALC_SET, "transit": swe.CALC_MTRANSIT}
GEOMETRIC_HORIZON = swe.BIT_DISC_CENTER | swe.BIT_NO_REFRACTION
# After "no rising or setting in the search window" (a body above or below the
# horizon all day), the search moves on by this much. Shorter than the library's
# own window of a day, so no event is stepped over.
NO_EVENT_STEP_DAYS = 0.5


def rise_set(request: RiseSetRequest) -> dict[str, object]:
    start = julian_day(request.start)
    if request.end is None:
        end = start + 1
    else:
        start, end = time_range(request.start, request.end, MAX_RISE_SET_DAYS)
    geopos = (request.longitude, request.latitude, request.altitude_m)
    extra = GEOMETRIC_HORIZON if request.horizon == "geometric" else 0
    events: dict[str, dict[str, list[float]]] = {}
    for body in request.bodies:
        events[body] = {}
        for event, code in RISE_SET_EVENTS.items():
            found: list[float] = []
            moment = start
            while moment < end:
                try:
                    status, times = swe.rise_trans(moment, BODIES[body], code | extra, geopos, request.pressure_hpa,
                                                   request.temperature_c, swe.FLG_SWIEPH)
                except Exception as exc:  # the binding raises broad exceptions
                    raise CoreError("RISE_SET_FAILED", f"Rise and set search failed for {body}",
                                    {"body": body, "event": event, "jd_ut": moment}) from exc
                if status == -2:
                    moment += NO_EVENT_STEP_DAYS
                    continue
                instant = float(times[0])
                if instant >= end:
                    break
                if instant >= start and (not found or instant - found[-1] > 1 / 1440):
                    found.append(instant)
                moment = instant + 1 / 1440
            events[body][event] = found
    return {
        "jd_start": start,
        "jd_end": end,
        "latitude": request.latitude,
        "longitude": request.longitude,
        "horizon": request.horizon,
        "events": events,
    }


# Stations are found as sign changes of the longitude's rate sampled once a day,
# then bisected. No body in STATION_BODIES turns twice within a day.
#
# THE RATE IS THE DERIVATIVE OF THE LONGITUDE THIS CORE REPORTS, NOT THE LIBRARY'S
# SPEED. The library's speed leaves out the rate of nutation (with SEFLG_NONUT the
# two agree to 1e-9 degree a day), a few millionths of a degree a day. Near a
# station a planet's speed changes so slowly that this moves the zero; measured
# over 1900-2100, by up to 51 s for Saturn, 94 s for Neptune and 23.5 min for
# Pluto. A station is where the reported longitude turns, so that longitude is
# differentiated.
STATION_STEP_DAYS = 1.0
STATION_PRECISION_DAYS = 1e-7  # about 0.01 s
RATE_STEP_DAYS = 1e-3


def stations(request: StationsRequest) -> dict[str, object]:
    start, end = time_range(request.start, request.end, MAX_STATION_DAYS)
    flags = BASE_FLAGS | zodiac_flags(request)
    position_flags = flags & ~swe.FLG_SPEED

    def speed(jd_ut: float) -> float:
        ahead = calc_body(jd_ut + RATE_STEP_DAYS, request.body, position_flags)[0][0]
        behind = calc_body(jd_ut - RATE_STEP_DAYS, request.body, position_flags)[0][0]
        return ((ahead - behind + 180) % 360 - 180) / (2 * RATE_STEP_DAYS)

    found: list[dict[str, object]] = []
    low, low_speed = start, speed(start)
    while low < end:
        high = min(low + STATION_STEP_DAYS, end)
        high_speed = speed(high)
        if (low_speed > 0) != (high_speed > 0):
            a, a_speed, b = low, low_speed, high
            while b - a > STATION_PRECISION_DAYS:
                middle = (a + b) / 2
                middle_speed = speed(middle)
                if (middle_speed > 0) == (a_speed > 0):
                    a, a_speed = middle, middle_speed
                else:
                    b = middle
            instant = (a + b) / 2
            values, returned_flags = calc_body(instant, request.body, flags)
            found.append({
                "jd_ut": instant,
                # Direct motion stopping is the station that begins the retrograde.
                "kind": "retrograde" if low_speed > 0 else "direct",
                "longitude": values[0],
                "ephemeris": ephemeris_used(returned_flags),
            })
        low, low_speed = high, high_speed
    return {"body": request.body, "jd_start": start, "jd_end": end, "stations": found}


OPERATIONS = {
    "positions": positions,
    "houses": houses,
    "sidereal_time": sidereal_time,
    "ayanamsa": ayanamsa,
    "find_longitude": find_longitude,
    "fixed_stars": fixed_stars,
    "eclipses": eclipses,
    "rise_set": rise_set,
    "stations": stations,
}
