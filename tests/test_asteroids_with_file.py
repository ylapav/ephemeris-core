# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Eros, Psyche, Nessus and Chariklo, each from its own short file (2026-12-27)."""

import pytest

from ephemeris_core.catalog import ASTEROIDS_WITH_FILE
from ephemeris_core.session import asteroid_file_present

# Geocentric apparent ecliptic longitude of date at 12:00 UT, from NASA JPL
# Horizons (quantity 31, centre 500@399), fetched 2026-12-27: another source than
# the files under test.
JPL = {
    "eros": {"1950-06-15": 111.2568008, "2000-01-01": 236.2762837, "2026-12-27": 291.7858756},
    "psyche": {"1950-06-15": 43.452504, "2000-01-01": 330.3347029, "2026-12-27": 169.5756332},
    "nessus": {"1950-06-15": 43.8365189, "2000-01-01": 272.9137957, "2026-12-27": 350.2312667},
    "chariklo": {"1950-06-15": 252.4941102, "2000-01-01": 151.2471567, "2026-12-27": 323.3470851},
}


def position(client, auth, body, day):
    return client.post("/v1/positions", headers=auth,
                       json={"times": [{"utc": f"{day}T12:00:00+00:00"}], "bodies": [body]})


@pytest.mark.parametrize("body", ASTEROIDS_WITH_FILE)
def test_the_file_gives_the_place_jpl_gives(client, auth, body):
    for day, longitude in JPL[body].items():
        response = position(client, auth, body, day)
        if not asteroid_file_present(body):
            assert response.json()["error"]["code"] == "EPHEMERIS_FILE_MISSING"
            continue
        found = response.json()["results"][0]["bodies"][body]
        assert found["ephemeris"] == "swieph"
        assert abs((found["longitude"] - longitude + 180) % 360 - 180) < 0.0005, (body, day)


@pytest.mark.parametrize("body", ASTEROIDS_WITH_FILE)
def test_outside_the_file_the_body_is_refused_not_guessed(client, auth, body):
    for day in ("1499-06-01", "2110-06-01"):
        response = position(client, auth, body, day)
        assert response.status_code == 422, (body, day)
        assert response.json()["error"]["code"] in {"EPHEMERIS_CALCULATION_FAILED", "EPHEMERIS_FILE_MISSING"}


def test_health_names_the_installed_files_and_a_missing_one_is_refused_by_name(client, auth, monkeypatch, tmp_path):
    assert set(client.get("/health").json()["engine"]["asteroids"]) == set(ASTEROIDS_WITH_FILE)
    monkeypatch.setattr("ephemeris_core.session.asteroid_file_names", lambda number: ("ast-none", ["none.se1"]))
    assert client.get("/health").json()["engine"]["asteroids"] == dict.fromkeys(ASTEROIDS_WITH_FILE, False)
    response = position(client, auth, "nessus", "2000-01-01")
    assert response.json()["error"]["code"] == "EPHEMERIS_FILE_MISSING"
    assert response.json()["error"]["details"]["body"] == "nessus"
