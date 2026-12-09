# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""The routes added in version 1.1 against values calculated without the core.

``reference_values.json`` carries, under ``extensions``, values written by
``make_reference_extensions.py``: the library called directly and, for rising,
setting and stations, a different search method. Limits: 0.01 degree for an
angle, one second for an instant.
"""

import json
from pathlib import Path

import pytest

from ephemeris_core.catalog import DWARF_PLANETS
from ephemeris_core.session import dwarf_planet_file_present

REFERENCE = json.loads((Path(__file__).parent / "reference_values.json").read_text(encoding="utf-8"))
DEGREE = 0.01
SECOND = 1 / 86400
VALUE_KEYS = ["longitude", "latitude", "distance", "speed_longitude", "speed_latitude", "speed_distance"]


def angle_difference(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def one(client, auth, path, body):
    response = client.post(path, json=body, headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


def assert_instants(got: list[float], expected: list[float], label: str) -> None:
    assert len(got) == len(expected), (label, got, expected)
    for found, wanted in zip(got, expected, strict=True):
        assert abs(found - wanted) < SECOND, (label, (found - wanted) * 86400, "seconds")


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
def test_fixed_stars(client, auth, case):
    expected = case["extensions"]["fixed_stars"]
    got = one(client, auth, "/v1/fixed-stars",
              {"times": [{"utc": case["utc"]}], "stars": [star["name"] for star in expected]})["results"][0]["stars"]
    for found, wanted in zip(got, expected, strict=True):
        assert found["catalog_name"] == wanted["catalog_name"]
        for key in ("longitude", "right_ascension"):
            assert angle_difference(found[key], wanted[key]) < DEGREE, (wanted["name"], key)
        for key in ("latitude", "declination"):
            assert abs(found[key] - wanted[key]) < DEGREE, (wanted["name"], key)
        assert found["magnitude"] == wanted["magnitude"]


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
def test_eclipses(client, auth, case):
    expected = case["extensions"]["eclipses"]
    got = one(client, auth, "/v1/eclipses", {"time": {"utc": case["utc"]}})
    for kind in ("solar", "lunar"):
        for direction in ("next", "previous"):
            found, wanted = got[kind][direction], expected[kind][direction]
            label = (kind, direction)
            assert abs(found["jd_ut"] - wanted["jd_ut"]) < SECOND, label
            assert found["type"] == wanted["type"], label
            assert angle_difference(found["longitude"], wanted["longitude"]) < DEGREE, label
            if kind == "solar":
                assert found["central"] == wanted["central"], label
                assert angle_difference(found["geographic_longitude"], wanted["geographic_longitude"]) < DEGREE
                assert abs(found["geographic_latitude"] - wanted["geographic_latitude"]) < DEGREE
    assert got["solar"]["previous"]["jd_ut"] < case["jd_ut"] < got["solar"]["next"]["jd_ut"]
    assert got["lunar"]["previous"]["jd_ut"] < case["jd_ut"] < got["lunar"]["next"]["jd_ut"]


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
@pytest.mark.parametrize("horizon", ["geometric", "almanac"])
def test_rise_set(client, auth, case, horizon):
    expected = case["extensions"]["rise_set"][horizon]
    got = one(client, auth, "/v1/rise-set", {
        "start": {"jd_ut": case["jd_ut"]}, "end": {"jd_ut": case["jd_ut"] + 3},
        "latitude": case["latitude"], "longitude": case["longitude"], "bodies": list(expected), "horizon": horizon,
    })["events"]
    for body, events in expected.items():
        for event, instants in events.items():
            assert_instants(got[body][event], instants, (body, event, horizon))


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
def test_stations(client, auth, case):
    for body, expected in case["extensions"]["stations"].items():
        got = one(client, auth, "/v1/stations", {"body": body, "start": {"jd_ut": case["jd_ut"]},
                                                 "end": {"jd_ut": case["jd_ut"] + 400}})["stations"]
        assert [item["kind"] for item in got] == [item["kind"] for item in expected], body
        assert_instants([item["jd_ut"] for item in got], [item["jd_ut"] for item in expected], body)
        for found, wanted in zip(got, expected, strict=True):
            assert angle_difference(found["longitude"], wanted["longitude"]) < DEGREE, body


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
def test_dwarf_planets(client, auth, case):
    """With its file installed a dwarf planet matches the library; without it, it is refused by name."""
    expected = case["extensions"]["dwarf_planets"]
    for name in DWARF_PLANETS:
        response = client.post("/v1/positions", json={"times": [{"jd_ut": case["jd_ut"]}], "bodies": [name]},
                               headers=auth)
        if dwarf_planet_file_present(name):
            assert response.status_code == 200, response.text
            found = response.json()["results"][0]["bodies"][name]
            assert found["ephemeris"] == "swieph"
            assert angle_difference(found["longitude"], expected[name][0]) < DEGREE, name
            assert [found[key] for key in VALUE_KEYS] == pytest.approx(expected[name], abs=1e-9), name
        else:
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "EPHEMERIS_FILE_MISSING"
            assert response.json()["error"]["details"]["body"] == name
