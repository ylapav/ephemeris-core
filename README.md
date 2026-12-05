# ephemeris-core

A thin HTTP layer over the [Swiss Ephemeris](https://www.astro.com/swisseph/). It returns raw astronomical values:
positions, house cusps, sidereal time, ayanamsa, and the instant at which a body reaches a given longitude. It contains
no interpretation and no chart-reading logic.

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).

- ephemeris-core: Copyright (C) 2026 Pavel Ylänne, AGPL-3.0-or-later
- Swiss Ephemeris and the data files in `ephe/`: Copyright (C) Astrodienst AG, Switzerland, used under AGPL-3.0
- [pyswisseph](https://github.com/astrorigin/pyswisseph): Copyright (C) Stanislas Marquis, AGPL-3.0

Every response carries an `X-Source-Code` header, and `GET /source` returns the license, the copyright lines and the
URL of the source code (AGPL section 13).

## The rule

**The public repository is always exactly the code that the production core runs.** A change to the core is pushed to
the public repository before, or at the same time as, it is deployed to production.

## API

All `/v1/*` routes need `Authorization: Bearer $CORE_API_KEY`. `/health` and `/source` are public.

| Route | Purpose |
| --- | --- |
| `POST /v1/positions` | Longitude, latitude, distance and speeds of one or more bodies at one or more instants; optional right ascension and declination; tropical or sidereal |
| `POST /v1/houses` | Cusps, ascendant, midheaven, ARMC and vertex |
| `POST /v1/sidereal-time` | Greenwich sidereal time |
| `GET /v1/ayanamsa?jd_ut=&mode=` | Ayanamsa value |
| `POST /v1/find-longitude` | The instant inside a range at which a body stands at a target longitude |
| `POST /v1/batch` | Up to 2000 of the above in one request and one ephemeris session; each succeeds or fails on its own |
| `GET /source` | License, copyright and source URL |
| `GET /health` | Service status |

An instant is `{"jd_ut": 2451545.0}` or `{"utc": "2000-01-01T12:00:00+00:00"}`.

Bodies: `sun`, `moon`, `mercury`, `venus`, `mars`, `jupiter`, `saturn`, `uranus`, `neptune`, `pluto`, `mean_node`,
`true_node`, `mean_apogee`, `osculating_apogee`, `chiron`, `pholus`, `ceres`, `pallas`, `juno`, `vesta`.

House systems: `placidus`, `koch`, `porphyry`, `regiomontanus`, `campanus`, `equal`, `whole_sign`.

Ayanamsas: `lahiri`, `fagan_bradley`, `deluce`, `raman`, `krishnamurti`, `yukteshwar`.

Positions use the Swiss Ephemeris flags `SEFLG_SWIEPH | SEFLG_SPEED`. Outside the shipped data files (years 1800-2399)
the library falls back to its Moshier model for some bodies (reported in the `ephemeris` field) and refuses others.

```bash
curl -X POST "$CORE_URL/v1/positions" \
  -H "Authorization: Bearer $CORE_API_KEY" -H "Content-Type: application/json" \
  -d '{"times":[{"utc":"2000-01-01T12:00:00+00:00"}],"bodies":["sun","moon"],"equatorial":true}'
```

Errors have the shape `{"ok": false, "error": {"code", "message", "details"}}`. Codes: `UNAUTHORIZED`, `INVALID_INPUT`,
`EPHEMERIS_CALCULATION_FAILED`, `HOUSES_UNDEFINED_AT_LATITUDE`, `HOUSE_CALCULATION_FAILED`, `SIDEREAL_TIME_FAILED`,
`AYANAMSA_FAILED`, `INVALID_TIME_RANGE`, `TIME_OUT_OF_RANGE`, `NO_CROSSING_IN_RANGE`, `INTERNAL_ERROR`.

## Configuration

| Variable | Meaning |
| --- | --- |
| `CORE_API_KEY` | Required. Without it every `/v1` request is refused. |
| `AGPL_SOURCE_URL` | Public URL of the source code this deployment runs. |
| `SWISS_EPHEMERIS_PATH` | Optional, defaults to `./ephe`. |

## Run and test

```bash
pip install -r requirements.txt
CORE_API_KEY=local-key uvicorn ephemeris_core.main:app --port 8090
pytest
ruff check .
```

`tests/reference_values.json` holds library outputs for invented instants; the tests require bit-for-bit equality.

## Deploying on Vercel

Import the repository as a new project, set `CORE_API_KEY` and `AGPL_SOURCE_URL`, and deploy. `vercel.json` routes every
path to `main.py`.
