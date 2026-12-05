# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""The core returns bit-for-bit the values the library gave the service it was split from.

``reference_values.json`` was recorded from that service before the split, for
invented instants. Equality here is exact: no tolerance.
"""

import json
from pathlib import Path

import pytest

REFERENCE = json.loads((Path(__file__).parent / "reference_values.json").read_text(encoding="utf-8"))
VALUE_KEYS = ["longitude", "latitude", "distance", "speed_longitude", "speed_latitude", "speed_distance"]


def batch(client, auth, operations):
    response = client.post("/v1/batch", json={"operations": operations}, headers=auth)
    assert response.status_code == 200, response.text
    return response.json()["results"]


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
@pytest.mark.parametrize("system", ["whole_sign", "placidus"])
def test_houses_and_positions_are_identical(client, auth, case, system):
    recorded = case["natal"][system]
    time = {"utc": case["utc"]}
    operations = [
        {"op": "houses", "time": time, "latitude": case["latitude"], "longitude": case["longitude"],
         "system": item["system"]}
        for item in recorded["houses"]
    ]
    if recorded["bodies"]:
        operations.append({"op": "positions", "times": [time], "bodies": list(recorded["bodies"])})
    results = batch(client, auth, operations)

    for item, result in zip(recorded["houses"], results, strict=False):
        if item["values"] is None:
            assert result["ok"] is False
            assert result["error"]["code"] == "HOUSES_UNDEFINED_AT_LATITUDE"
        else:
            for key, value in item["values"].items():
                assert result["result"][key] == value, key
    if recorded["bodies"]:
        assert results[-1]["ok"], results[-1]
        got = results[-1]["result"]["results"][0]
        assert got["jd_ut"] == case["jd_ut"]
        for body, values in recorded["bodies"].items():
            assert [got["bodies"][body][key] for key in VALUE_KEYS] == values, body


@pytest.mark.parametrize("case", REFERENCE, ids=lambda case: case["utc"])
def test_sidereal_time_ayanamsa_and_solver_are_identical(client, auth, case):
    jd = case["jd_ut"]
    design = case["design"]
    results = batch(client, auth, [
        {"op": "sidereal_time", "time": {"utc": case["utc"]}},
        {"op": "ayanamsa", "jd_ut": jd},
        {"op": "find_longitude", "body": "sun", "target_longitude": design["target"], "start": {"jd_ut": jd - 100},
         "end": {"jd_ut": jd - 70}, "expand_days": 5, "max_attempts": 10, "report_bodies": list(design["bodies"])},
    ])
    assert results[0]["result"]["greenwich_sidereal_hours"] == case["sidereal_hours"]
    assert results[1]["result"]["value_degrees"] == case["lahiri"]
    found = results[2]["result"]
    assert found["jd_ut"] == design["jd_ut"]
    for body, values in design["bodies"].items():
        assert [found["positions"][body][key] for key in VALUE_KEYS] == values, body
