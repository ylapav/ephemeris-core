# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""The calculations. Every function here must run inside ``ephemeris_session``."""

from datetime import UTC

import swisseph as swe

from ephemeris_core.catalog import AYANAMSAS, BODIES, HOUSE_SYSTEMS, POLAR_LIMITED_SYSTEMS
from ephemeris_core.errors import CoreError
from ephemeris_core.schemas import (
    AyanamsaRequest,
    FindLongitudeRequest,
    HousesRequest,
    PositionsRequest,
    SiderealTimeRequest,
    TimeSpec,
    ZodiacSettings,
)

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


OPERATIONS = {
    "positions": positions,
    "houses": houses,
    "sidereal_time": sidereal_time,
    "ayanamsa": ayanamsa,
    "find_longitude": find_longitude,
}
