# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

import os

import pytest

from ephemeris_core.config import get_settings

NOON = {"jd_ut": 2451545.0}


def test_source_and_health_are_public(client):
    source = client.get("/source").json()
    assert source["license"] == "AGPL-3.0-or-later"
    assert source["source_code_url"] == "https://example.org/source"
    assert any("Astrodienst" in line for line in source["copyright"])
    health = client.get("/health").json()
    assert health["ok"] is True
    assert health["engine"]["library"] == "pyswisseph"


@pytest.mark.parametrize(("method", "path"), [("get", "/health"), ("get", "/source"), ("get", "/nope"),
                                              ("get", "/v1/ayanamsa?jd_ut=2451545"), ("post", "/v1/batch")])
def test_every_response_names_the_source(client, method, path):
    assert getattr(client, method)(path).headers["x-source-code"] == "https://example.org/source"


def test_api_key_is_required(client):
    body = {"times": [NOON], "bodies": ["sun"]}
    assert client.post("/v1/positions", json=body).status_code == 401
    wrong = client.post("/v1/positions", json=body, headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "UNAUTHORIZED"


def test_an_unconfigured_key_admits_nobody(client, monkeypatch):
    monkeypatch.setenv("CORE_API_KEY", "")
    response = client.get("/v1/ayanamsa?jd_ut=2451545", headers={"Authorization": "Bearer "})
    assert response.status_code == 401


def test_equatorial_and_sidereal_positions(client, auth):
    tropical = client.post("/v1/positions", json={"times": [NOON], "bodies": ["sun"], "equatorial": True},
                           headers=auth).json()["results"][0]["bodies"]["sun"]
    assert 0 <= tropical["right_ascension"] < 360
    assert -24 < tropical["declination"] < 24
    sidereal = client.post("/v1/positions", json={"times": [NOON], "bodies": ["sun"], "zodiac": "sidereal"},
                           headers=auth).json()["results"][0]["bodies"]["sun"]
    ayanamsa = client.get("/v1/ayanamsa?jd_ut=2451545", headers=auth).json()["value_degrees"]
    assert abs((tropical["longitude"] - sidereal["longitude"]) % 360 - ayanamsa) < 0.01


def test_polar_placidus_is_refused_by_name_and_whole_sign_works(client, auth):
    body = {"time": NOON, "latitude": 75.0, "longitude": 20.0, "system": "placidus"}
    refused = client.post("/v1/houses", json=body, headers=auth)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "HOUSES_UNDEFINED_AT_LATITUDE"
    whole = client.post("/v1/houses", json={**body, "system": "whole_sign"}, headers=auth)
    assert whole.status_code == 200
    assert len(whole.json()["cusps"]) == 12
    assert {"ascendant", "midheaven", "armc", "vertex"} <= set(whole.json())


@pytest.mark.parametrize("utc", ["1100-01-01T00:00:00+00:00", "3001-01-01T00:00:00+00:00"])
def test_a_date_outside_the_data_files_names_the_body(client, auth, utc):
    time = {"utc": utc}
    response = client.post("/v1/positions", json={"times": [time], "bodies": ["sun", "chiron"]}, headers=auth)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EPHEMERIS_CALCULATION_FAILED"
    assert response.json()["error"]["details"]["body"] == "chiron"
    sun = client.post("/v1/positions", json={"times": [time], "bodies": ["sun"]}, headers=auth).json()
    assert sun["results"][0]["bodies"]["sun"]["ephemeris"] == "moshier"


# The shipped files: sepl, semo and seas for 1200-1799, 1800-2399 and 2400-2999.
@pytest.mark.parametrize("utc", ["1200-01-09T00:00:00+00:00", "1799-12-31T23:00:00+00:00",
                                 "1800-01-01T01:00:00+00:00", "2399-12-31T23:00:00+00:00",
                                 "2400-01-01T01:00:00+00:00", "2999-12-30T00:00:00+00:00"])
def test_every_body_comes_from_the_files_from_1200_to_2999(client, auth, utc):
    bodies = ["sun", "moon", "mercury", "pluto", "chiron", "pholus", "ceres", "pallas", "juno", "vesta"]
    response = client.post("/v1/positions", json={"times": [{"utc": utc}], "bodies": bodies}, headers=auth)
    assert response.status_code == 200, response.text
    found = response.json()["results"][0]["bodies"]
    assert {body: found[body]["ephemeris"] for body in bodies} == dict.fromkeys(bodies, "swieph")


def test_one_failed_operation_does_not_fail_the_batch(client, auth):
    operations = [
        {"op": "houses", "time": NOON, "latitude": 80.0, "longitude": 0.0, "system": "placidus"},
        {"op": "sidereal_time", "time": NOON},
    ]
    results = client.post("/v1/batch", json={"operations": operations}, headers=auth).json()["results"]
    assert [item["ok"] for item in results] == [False, True]


def test_find_longitude_for_the_moon_and_a_range_without_a_crossing(client, auth):
    start = client.post("/v1/positions", json={"times": [NOON], "bodies": ["moon"]},
                        headers=auth).json()["results"][0]["bodies"]["moon"]["longitude"]
    target = (start + 25) % 360
    body = {"body": "moon", "target_longitude": target, "start": NOON, "end": {"jd_ut": 2451545.0 + 4}}
    moon = client.post("/v1/find-longitude", json=body, headers=auth)
    assert moon.status_code == 200, moon.text
    assert abs(moon.json()["longitude"] - target) < 1e-6
    # A range far wider than half a revolution must never yield a wrong instant.
    for goal in range(0, 360, 20):
        wide = client.post("/v1/find-longitude", json={**body, "target_longitude": goal, "end": {"jd_ut": 2451565.0},
                                                       "expand_days": 2, "max_attempts": 8}, headers=auth)
        if wide.status_code == 200:
            assert abs((wide.json()["longitude"] - goal + 180) % 360 - 180) < 1e-6
        else:
            assert wide.json()["error"]["code"] == "NO_CROSSING_IN_RANGE"
    sun = {"body": "sun", "target_longitude": 281.0, "start": NOON, "end": {"jd_ut": 2451545.0 + 5}}
    found = client.post("/v1/find-longitude", json=sun, headers=auth)
    assert found.status_code == 200, found.text
    assert abs(found.json()["longitude"] - 281.0) < 1e-6
    missing = client.post("/v1/find-longitude", json={**sun, "target_longitude": 100.0}, headers=auth)
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "NO_CROSSING_IN_RANGE"


@pytest.mark.parametrize("body", [
    {"times": [{}], "bodies": ["sun"]},
    {"times": [{"utc": "2000-01-01T00:00:00"}], "bodies": ["sun"]},
    {"times": [NOON], "bodies": ["planet-x"]},
    {"times": [NOON], "bodies": ["sun"], "ayanamsa": "unknown"},
])
def test_invalid_input(client, auth, body):
    response = client.post("/v1/positions", json=body, headers=auth)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_INPUT"


def test_batches_release_every_file_handle(client, auth):
    sample = os.path.join(get_settings().ephemeris_path, "seas_18.se1")

    def free_descriptors() -> int:
        handles = []
        try:
            while len(handles) < 4000:
                handles.append(open(sample, "rb"))  # noqa: SIM115 - counting, not using
        except OSError:
            pass
        count = len(handles)
        for handle in handles:
            handle.close()
        return count

    operations = [{"op": "positions", "times": [NOON], "bodies": ["sun", "moon", "chiron"]}]
    client.post("/v1/batch", json={"operations": operations}, headers=auth)
    before = free_descriptors()
    for _ in range(100):
        client.post("/v1/batch", json={"operations": operations}, headers=auth)
    assert free_descriptors() == before
