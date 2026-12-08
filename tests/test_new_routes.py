# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Fixed stars, eclipses, rising and setting, stations and dwarf planets (version 1.1)."""

import swisseph as swe

from ephemeris_core import calc
from ephemeris_core.catalog import DWARF_PLANETS
from ephemeris_core.config import get_settings
from ephemeris_core.session import OPERATION_NAMES
from tests.make_reference_extensions import altitude_function, bisect

NOON = {"jd_ut": 2451545.0}
SECOND = 1 / 86400


def post(client, auth, path, body, status=200):
    response = client.post(path, json=body, headers=auth)
    assert response.status_code == status, response.text
    return response.json()


def test_health_says_what_the_core_can_answer(client):
    engine = client.get("/health").json()["engine"]
    assert engine["operations"] == list(OPERATION_NAMES) == list(calc.OPERATIONS)
    assert set(engine["dwarf_planets"]) == set(DWARF_PLANETS)
    assert engine["fixed_stars"] is True


def test_sidereal_star_is_the_tropical_star_less_the_ayanamsa(client, auth):
    body = {"times": [NOON], "stars": ["Spica", ",alTau"]}
    tropical = post(client, auth, "/v1/fixed-stars", body)["results"][0]["stars"]
    sidereal = post(client, auth, "/v1/fixed-stars", {**body, "zodiac": "sidereal"})["results"][0]["stars"]
    ayanamsa = client.get("/v1/ayanamsa?jd_ut=2451545", headers=auth).json()["value_degrees"]
    # The ayanamsa is a mean value; the tropical longitude includes nutation (as for planets).
    for t, s in zip(tropical, sidereal, strict=True):
        assert abs((t["longitude"] - s["longitude"]) % 360 - ayanamsa) < 0.01
    assert tropical[1]["catalog_name"] == "Aldebaran,alTau"
    assert tropical[0]["magnitude"] < 1.1


def test_star_errors_are_named(client, auth, monkeypatch, tmp_path):
    missing = post(client, auth, "/v1/fixed-stars", {"times": [NOON], "stars": ["Nonexistent"]}, 422)
    assert missing["error"]["code"] == "FIXED_STAR_NOT_FOUND"
    assert missing["error"]["details"]["star"] == "Nonexistent"
    for refused in (["Al%"], ["Sirius", "sirius"], []):
        assert post(client, auth, "/v1/fixed-stars", {"times": [NOON], "stars": refused}, 400)["error"]["code"] == \
            "INVALID_INPUT"
    monkeypatch.setenv("SWISS_EPHEMERIS_PATH", str(tmp_path))
    catalog = post(client, auth, "/v1/fixed-stars", {"times": [NOON], "stars": ["Sirius"]}, 422)
    assert catalog["error"]["code"] == "FIXED_STAR_CATALOG_MISSING"


def test_eclipses_match_the_published_record(client, auth):
    """Three recent eclipses, type and day as every almanac lists them."""
    found = post(client, auth, "/v1/eclipses", {"time": {"utc": "2023-03-01T00:00:00+00:00"}, "kinds": ["solar"],
                                                "directions": ["next"]})["solar"]["next"]
    assert (found["type"], found["central"]) == ("hybrid", True)
    assert abs(found["jd_ut"] - swe.julday(2023, 4, 20, 4.28)) < 0.01  # 2023-04-20, about 04:17 UT
    april = post(client, auth, "/v1/eclipses", {"time": {"utc": "2024-04-09T00:00:00+00:00"}, "kinds": ["solar"],
                                                "directions": ["previous"]})["solar"]["previous"]
    assert april["type"] == "total"
    assert abs(april["jd_ut"] - swe.julday(2024, 4, 8, 18.28)) < 0.01  # 2024-04-08, about 18:17 UT
    assert -110 < april["geographic_longitude"] < -100 and 20 < april["geographic_latitude"] < 30
    assert abs((april["longitude"] - 19.4 + 180) % 360 - 180) < 0.2  # 19 degrees Aries
    march = post(client, auth, "/v1/eclipses", {"time": {"utc": "2025-03-01T00:00:00+00:00"}, "kinds": ["lunar"],
                                                "directions": ["next"]})
    assert set(march) == {"jd_ut", "lunar", "engine"}
    assert march["lunar"]["next"]["type"] == "total"
    assert abs(march["lunar"]["next"]["jd_ut"] - swe.julday(2025, 3, 14, 6.98)) < 0.01  # 2025-03-14, 06:59 UT


def test_midnight_sun_and_polar_night_against_the_altitude(client, auth):
    """69.6 N through the midnight sun and the polar night: every rising and setting, none invented."""
    for start, days in ((2461161.5, 120), (2461355.5, 60)):  # 2026-05-01 and 2026-11-12
        for horizon in ("geometric", "almanac"):
            got = post(client, auth, "/v1/rise-set", {
                "start": {"jd_ut": start}, "end": {"jd_ut": start + days}, "latitude": 69.6, "longitude": 19.0,
                "horizon": horizon})["events"]["sun"]
            swe.set_ephe_path(get_settings().ephemeris_path)
            altitude = altitude_function(swe.SUN, 69.6, 19.0, horizon)
            expected: dict[str, list[float]] = {"rise": [], "set": []}
            step, moment, before = 10 / 1440, start, altitude(start)
            while moment < start + days:
                after = altitude(moment + step)
                if (before > 0) != (after > 0):
                    expected["rise" if after > 0 else "set"].append(bisect(altitude, moment, moment + step))
                moment, before = moment + step, after
            swe.set_topo(0, 0, 0)
            swe.close()
            for event in ("rise", "set"):
                assert len(got[event]) == len(expected[event]), (horizon, event)
                assert all(abs(a - b) < SECOND for a, b in zip(got[event], expected[event], strict=True))
            assert len(got["transit"]) == days


def test_rise_set_refusals(client, auth):
    body = {"start": NOON, "latitude": 60.0, "longitude": 25.0}
    assert post(client, auth, "/v1/rise-set", {**body, "bodies": ["mean_node"]}, 400)["error"]["code"] == \
        "INVALID_INPUT"
    too_long = post(client, auth, "/v1/rise-set", {**body, "end": {"jd_ut": 2451545.0 + 400}}, 422)
    assert too_long["error"]["code"] == "INVALID_TIME_RANGE"
    one_day = post(client, auth, "/v1/rise-set", body)
    assert one_day["jd_end"] - one_day["jd_start"] == 1
    assert [len(one_day["events"]["sun"][event]) for event in ("rise", "set", "transit")] == [1, 1, 1]


def test_stations_alternate_and_refuse_bodies_that_never_station(client, auth):
    found = post(client, auth, "/v1/stations", {"body": "mercury", "start": NOON,
                                                "end": {"jd_ut": 2451545.0 + 3653}})["stations"]
    kinds = [item["kind"] for item in found]
    assert all(a != b for a, b in zip(kinds, kinds[1:], strict=False))
    assert 60 <= len(found) <= 66  # three or four retrograde periods a year
    for body in ("sun", "moon", "mean_node", "true_node"):
        refused = post(client, auth, "/v1/stations", {"body": body, "start": NOON, "end": {"jd_ut": 2451600.0}}, 400)
        assert refused["error"]["code"] == "INVALID_INPUT"
    too_long = post(client, auth, "/v1/stations", {"body": "pluto", "start": NOON, "end": {"jd_ut": 2451545.0 + 40000}},
                    422)
    assert too_long["error"]["code"] == "INVALID_TIME_RANGE"


def test_a_station_is_where_the_reported_longitude_turns(client, auth):
    """Not where the library's speed is zero: that speed leaves out the rate of nutation."""
    station = post(client, auth, "/v1/stations", {"body": "pluto", "start": {"utc": "2015-04-01T00:00:00+00:00"},
                                                  "end": {"utc": "2015-05-01T00:00:00+00:00"}})["stations"][0]
    moment = station["jd_ut"]
    positions = post(client, auth, "/v1/positions", {"times": [{"jd_ut": moment - 0.05}, {"jd_ut": moment},
                                                               {"jd_ut": moment + 0.05}], "bodies": ["pluto"]})
    longitudes = [item["bodies"]["pluto"]["longitude"] for item in positions["results"]]
    assert longitudes[1] > longitudes[0] and longitudes[1] > longitudes[2]  # the turning point itself
    library_speed = positions["results"][1]["bodies"]["pluto"]["speed_longitude"]
    assert library_speed != 0 and abs(library_speed) < 2e-5


def test_new_operations_run_in_one_batch(client, auth):
    operations = [
        {"op": "fixed_stars", "times": [NOON, {"jd_ut": 2451545.0 + 365.25}], "stars": ["Regulus"]},
        {"op": "eclipses", "time": NOON, "kinds": ["lunar"]},
        {"op": "rise_set", "start": NOON, "latitude": 60.0, "longitude": 25.0, "bodies": ["sun", "moon"]},
        {"op": "stations", "body": "mars", "start": NOON, "end": {"jd_ut": 2451545.0 + 800}},
        {"op": "stations", "body": "sun", "start": NOON, "end": {"jd_ut": 2451546.0}},
    ]
    response = client.post("/v1/batch", json={"operations": operations[:4]}, headers=auth)
    assert response.status_code == 200
    assert [item["ok"] for item in response.json()["results"]] == [True] * 4
    regulus = [moment["stars"][0] for moment in response.json()["results"][0]["result"]["results"]]
    assert 0.012 < regulus[1]["longitude"] - regulus[0]["longitude"] < 0.016  # precession 50.3" a year, and nutation
    assert client.post("/v1/batch", json={"operations": operations}, headers=auth).status_code == 400
