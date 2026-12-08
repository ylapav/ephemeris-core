# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Request models."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ephemeris_core.catalog import AYANAMSAS, BODIES, HOUSE_SYSTEMS, RISE_SET_BODIES, STATION_BODIES

MAX_TIMES = 1000
MAX_BODIES = len(BODIES)
MAX_BATCH_OPERATIONS = 2000
MAX_FIXED_STARS = 100
MAX_RISE_SET_DAYS = 366
MAX_STATION_DAYS = 36525  # one century
# A star is named as in the catalogue: traditional name, or a comma and the
# Bayer or Flamsteed designation (",alTau"). No search wildcards.
STAR_NAME_PATTERN = r"^[A-Za-z0-9,][A-Za-z0-9 ,'.\-]{0,39}$"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TimeSpec(StrictModel):
    """One instant: either a Julian Day (UT) or a timezone-aware UTC datetime."""

    jd_ut: float | None = None
    utc: datetime | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> "TimeSpec":
        if (self.jd_ut is None) == (self.utc is None):
            raise ValueError("give exactly one of jd_ut or utc")
        if self.utc is not None and self.utc.tzinfo is None:
            raise ValueError("utc must carry a timezone offset")
        return self


def _known(value: str, table: dict, kind: str) -> str:
    if value not in table:
        raise ValueError(f"unknown {kind}: {value}")
    return value


class ZodiacSettings(StrictModel):
    zodiac: Literal["tropical", "sidereal"] = "tropical"
    ayanamsa: str = "lahiri"

    @model_validator(mode="after")
    def known_ayanamsa(self):
        _known(self.ayanamsa, AYANAMSAS, "ayanamsa")
        return self


def _check_bodies(bodies: list[str]) -> list[str]:
    for body in bodies:
        _known(body, BODIES, "body")
    if len(set(bodies)) != len(bodies):
        raise ValueError("bodies must not repeat")
    return bodies


class PositionsRequest(ZodiacSettings):
    times: list[TimeSpec] = Field(min_length=1, max_length=MAX_TIMES)
    bodies: list[str] = Field(min_length=1, max_length=MAX_BODIES)
    equatorial: bool = False

    @model_validator(mode="after")
    def known_bodies(self):
        _check_bodies(self.bodies)
        return self


class HousesRequest(ZodiacSettings):
    time: TimeSpec
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    system: str = "placidus"

    @model_validator(mode="after")
    def known_system(self):
        _known(self.system, HOUSE_SYSTEMS, "house system")
        return self


class SiderealTimeRequest(StrictModel):
    time: TimeSpec


class AyanamsaRequest(StrictModel):
    jd_ut: float
    mode: str = "lahiri"

    @model_validator(mode="after")
    def known_mode(self):
        _known(self.mode, AYANAMSAS, "ayanamsa")
        return self


class FindLongitudeRequest(ZodiacSettings):
    """Find when a body stands at a given ecliptic longitude inside a time range.

    The solver bisects. It needs the body to cross the target between the two ends
    of the range, moving less than 180 degrees across it. If the ends do not
    bracket the target, the range is widened by ``expand_days`` on both sides, up
    to ``max_attempts`` bracket tests in total.
    """

    body: str
    target_longitude: float = Field(ge=0, lt=360)
    start: TimeSpec
    end: TimeSpec
    iterations: int = Field(default=48, ge=1, le=80)
    expand_days: float = Field(default=0, ge=0, le=100)
    max_attempts: int = Field(default=1, ge=1, le=20)
    report_bodies: list[str] = Field(default_factory=list, max_length=MAX_BODIES)

    @model_validator(mode="after")
    def known_bodies(self):
        _known(self.body, BODIES, "body")
        _check_bodies(self.report_bodies)
        return self


class FixedStarsRequest(ZodiacSettings):
    """Positions of fixed stars from the Swiss Ephemeris star catalogue (``sefstars.txt``), at one or more instants."""

    times: list[TimeSpec] = Field(min_length=1, max_length=MAX_TIMES)
    stars: list[Annotated[str, Field(pattern=STAR_NAME_PATTERN)]] = Field(min_length=1, max_length=MAX_FIXED_STARS)

    @model_validator(mode="after")
    def distinct_stars(self):
        if len({star.strip().lower() for star in self.stars}) != len(self.stars):
            raise ValueError("stars must not repeat")
        return self


class EclipsesRequest(ZodiacSettings):
    """The eclipses nearest to an instant: the next one, the previous one, or both, of each kind asked for."""

    time: TimeSpec
    kinds: list[Literal["solar", "lunar"]] = Field(default_factory=lambda: ["solar", "lunar"], min_length=1,
                                                    max_length=2)
    directions: list[Literal["next", "previous"]] = Field(default_factory=lambda: ["next", "previous"],
                                                          min_length=1, max_length=2)

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.kinds)) != len(self.kinds) or len(set(self.directions)) != len(self.directions):
            raise ValueError("kinds and directions must not repeat")
        return self


class RiseSetRequest(StrictModel):
    """Risings, settings and upper meridian transits at one place, from ``start`` until ``end``.

    ``almanac`` is the upper limb on the horizon with standard refraction (what an
    almanac prints as sunrise); ``geometric`` is the centre of the disc on the true
    horizon, without refraction.
    """

    start: TimeSpec
    end: TimeSpec | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    altitude_m: float = Field(default=0.0, ge=-500, le=9000)
    bodies: list[str] = Field(default_factory=lambda: ["sun"], min_length=1, max_length=len(RISE_SET_BODIES))
    horizon: Literal["almanac", "geometric"] = "almanac"
    pressure_hpa: float = Field(default=1013.25, ge=0, le=1100)
    temperature_c: float = Field(default=10.0, ge=-100, le=60)

    @model_validator(mode="after")
    def known_bodies(self):
        _check_bodies(self.bodies)
        for body in self.bodies:
            _known(body, dict.fromkeys(RISE_SET_BODIES), "body for rise and set")
        return self


class StationsRequest(ZodiacSettings):
    """The instants inside a range at which a body's longitude stops and turns."""

    body: str
    start: TimeSpec
    end: TimeSpec

    @model_validator(mode="after")
    def known_body(self):
        _known(self.body, dict.fromkeys(STATION_BODIES), "body for stations")
        return self


class PositionsOperation(PositionsRequest):
    op: Literal["positions"]


class HousesOperation(HousesRequest):
    op: Literal["houses"]


class SiderealTimeOperation(SiderealTimeRequest):
    op: Literal["sidereal_time"]


class AyanamsaOperation(AyanamsaRequest):
    op: Literal["ayanamsa"]


class FindLongitudeOperation(FindLongitudeRequest):
    op: Literal["find_longitude"]


class FixedStarsOperation(FixedStarsRequest):
    op: Literal["fixed_stars"]


class EclipsesOperation(EclipsesRequest):
    op: Literal["eclipses"]


class RiseSetOperation(RiseSetRequest):
    op: Literal["rise_set"]


class StationsOperation(StationsRequest):
    op: Literal["stations"]


Operation = Annotated[
    PositionsOperation | HousesOperation | SiderealTimeOperation | AyanamsaOperation | FindLongitudeOperation
    | FixedStarsOperation | EclipsesOperation | RiseSetOperation | StationsOperation,
    Field(discriminator="op"),
]


class BatchRequest(StrictModel):
    operations: list[Operation] = Field(min_length=1, max_length=MAX_BATCH_OPERATIONS)
