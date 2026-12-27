# ephemeris-core

A thin HTTP layer over the [Swiss Ephemeris](https://www.astro.com/swisseph/). It returns raw astronomical values:
positions, house cusps, sidereal time, ayanamsa, the instant at which a body reaches a given longitude, fixed stars,
eclipses, risings and settings, and stations. It contains no interpretation and no chart-reading logic.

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
| `POST /v1/fixed-stars` | Longitude, latitude, right ascension, declination and magnitude of named stars at one or more instants (`sefstars.txt`); tropical or sidereal |
| `POST /v1/eclipses` | The next and the previous solar and lunar eclipse from an instant: type, instant of maximum, ecliptic longitude at maximum, and for a solar eclipse whether it is central and where on Earth it is greatest |
| `POST /v1/rise-set` | Risings, settings and upper meridian transits of the Sun, the Moon or a planet at a place, over up to 366 days; `almanac` or `geometric` horizon |
| `POST /v1/stations` | The instants inside a range of up to a century at which a body's longitude turns retrograde or direct |
| `POST /v1/batch` | Up to 2000 of the above in one request and one ephemeris session; each succeeds or fails on its own (`op`: `positions`, `houses`, `sidereal_time`, `ayanamsa`, `find_longitude`, `fixed_stars`, `eclipses`, `rise_set`, `stations`) |
| `GET /source` | License, copyright and source URL |
| `GET /health` | Service status |

An instant is `{"jd_ut": 2451545.0}` or `{"utc": "2000-01-01T12:00:00+00:00"}`.

Bodies: `sun`, `moon`, `mercury`, `venus`, `mars`, `jupiter`, `saturn`, `uranus`, `neptune`, `pluto`, `mean_node`,
`true_node`, `mean_apogee`, `osculating_apogee`, `chiron`, `pholus`, `ceres`, `pallas`, `juno`, `vesta`, and the dwarf
planets `eris`, `sedna`, `haumea`, `makemake`, `quaoar`, `orcus`, `ixion` and the asteroids and centaurs `psyche`,
`eros`, `nessus`, `chariklo` (see *Data files*).

House systems: `placidus`, `koch`, `porphyry`, `regiomontanus`, `campanus`, `equal`, `whole_sign`.

Ayanamsas: `lahiri`, `fagan_bradley`, `deluce`, `raman`, `krishnamurti`, `yukteshwar`.

Positions use the Swiss Ephemeris flags `SEFLG_SWIEPH | SEFLG_SPEED`. Outside the shipped data files (1200-01-01 Julian
calendar to 2999-12-31) the library falls back to its Moshier model for some bodies (reported in the `ephemeris` field)
and refuses others.

Definitions the search routes use:

- **Eclipses** come from `swe_sol_eclipse_when_glob`, `swe_lun_eclipse_when` and `swe_sol_eclipse_where`. Types:
  `total`, `annular`, `hybrid` (annular along part of the path), `partial`, and for the Moon `penumbral`. The
  `longitude` is the Sun's at a solar eclipse and the Moon's at a lunar one.
- **Rising and setting** come from `swe_rise_trans`. `almanac`: the upper limb on the horizon with refraction (pressure
  and temperature can be given; defaults 1013.25 hPa and 10 °C). `geometric`: the centre of the disc on the true
  horizon, no refraction. A body that does not rise or set (midnight sun, polar night) simply has no event that day.
- **A station** is the instant at which the reported longitude turns. It is found from the derivative of that
  longitude, not from the library's `speed_longitude`, which leaves out the rate of nutation and would place a
  station up to 51 s (Saturn), 94 s (Neptune) or 23.5 min (Pluto) away from the turning point (measured 1900-2100).

```bash
curl -X POST "$CORE_URL/v1/positions" \
  -H "Authorization: Bearer $CORE_API_KEY" -H "Content-Type: application/json" \
  -d '{"times":[{"utc":"2000-01-01T12:00:00+00:00"}],"bodies":["sun","moon"],"equatorial":true}'
```

Errors have the shape `{"ok": false, "error": {"code", "message", "details"}}`. Codes: `UNAUTHORIZED`, `INVALID_INPUT`,
`EPHEMERIS_CALCULATION_FAILED`, `HOUSES_UNDEFINED_AT_LATITUDE`, `HOUSE_CALCULATION_FAILED`, `SIDEREAL_TIME_FAILED`,
`AYANAMSA_FAILED`, `INVALID_TIME_RANGE`, `TIME_OUT_OF_RANGE`, `NO_CROSSING_IN_RANGE`, `EPHEMERIS_FILE_MISSING`,
`FIXED_STAR_NOT_FOUND`, `FIXED_STAR_CATALOG_MISSING`, `ECLIPSE_SEARCH_FAILED`, `RISE_SET_FAILED`, `INTERNAL_ERROR`.

`GET /health` reports, under `engine`, the batch operations this core answers, which dwarf planet files are installed
(`dwarf_planets`), which asteroid and centaur files are (`asteroids`) and whether the star catalogue is (`fixed_stars`).

## Data files

`ephe/` holds files of the official Swiss Ephemeris distribution, byte for byte as published in the Astrodienst
repository [aloistr/swisseph](https://github.com/aloistr/swisseph/tree/2f18c14c37ecf96264e87b2b6ed67b2028ae0c96/ephe),
commit `2f18c14c37ecf96264e87b2b6ed67b2028ae0c96` (2026-04-18, DE441):

| File | Years | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `sepl_12.se1` | 1200-1799 | 483814 | `ef2ec37b2a85ff13d2deed4182997bd6a51b068ee1592a0c02bcee955c2ad70e` |
| `semo_12.se1` | 1200-1799 | 1305995 | `140856b57eba60c4cbdb3d41ca84deffacaf7521e791fb5cbb0fa0e6c03e475b` |
| `seas_12.se1` | 1200-1799 | 223387 | `167d20bbb06037d28aad943173c1a89614e954c9877283c949fad6155375ccdc` |
| `sepl_18.se1` | 1800-2399 | 484061 | `b8e657c1f5a9c51821ef973baf233a3c07137101e35b95e00ac0e9eeea7fbeb8` |
| `semo_18.se1` | 1800-2399 | 1304771 | `7034c7825a0fef2f660d99161aa8e60429adfa315d269ac68042ef5a5e6319bf` |
| `seas_18.se1` | 1800-2399 | 223004 | `6559b0fc637eaed42ae747187cfd1426540d12b08114603bc39fd13f3bf80c83` |
| `sepl_24.se1` | 2400-2999 | 483414 | `6ba91664fa324126d6f6bb56abcac51139144475c248ddccc485b839acfef5e8` |
| `semo_24.se1` | 2400-2999 | 1308128 | `2b8b5274351222bc2b40b1427f6a814c5e5e4a2a59047177f6b272d038ee9e4c` |
| `seas_24.se1` | 2400-2999 | 222674 | `1abc58a0408645f34a60272a3bef97cb8e15e70bdbcf036577b68700655f068d` |
| `sefstars.txt` | star catalogue | 136618 | `18b0dcafbe5b7240773daba2c038a325f5b3fc4163f61e0a7f4e92abd4f517c6` |

The dwarf planet files are not in that repository. Astrodienst's own download page,
<https://www.astro.com/ftp/swisseph/ephe/>, sends them to <https://ephe.scryr.io/ephe/>, and they were downloaded from
there on 2026-12-08, byte for byte (the long files, 3000 BCE to 3000 CE). A core without one of them refuses that body
with `EPHEMERIS_FILE_MISSING`.

| Body | Number | Path | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `eris` | 136199 | `ephe/ast136/s136199.se1` | 568526 | `17c02fa1c3789d08a0c554cb169acbcb334f3a153a310dbf195da2d2e7fa7012` |
| `sedna` | 90377 | `ephe/ast90/se90377.se1` | 119088 | `f4f819531907a0ddc984de90ef88e54da0b0bfa7754d805e5fdb751ca5b5f25c` |
| `haumea` | 136108 | `ephe/ast136/s136108.se1` | 438626 | `3945c8567f6953fafca4eddd3d37f92602380cfc1ad2bddb17f485b9f924a2d9` |
| `makemake` | 136472 | `ephe/ast136/s136472.se1` | 291813 | `e15ff6677f01d2f177750db56e0130739fe4eff1d444ec02d8177118fd233f8c` |
| `quaoar` | 50000 | `ephe/ast50/se50000.se1` | 294102 | `e2f9fb71b0f2095c9440ec8314ece9f6b1e355499b0927bc8da580d2f5d2a465` |
| `orcus` | 90482 | `ephe/ast90/se90482.se1` | 442580 | `db17a87dcb97fef97a8a838ae107caf8918aa07955b25dc3502e976803f2e189` |
| `ixion` | 28978 | `ephe/ast28/se28978.se1` | 155889 | `0a05bff0237f69c834d422b4f1b0262c556a76b18e5374d36d99f901d8908253` |

Four asteroids and centaurs come as Astrodienst's short files, downloaded on 2026-12-27 from the same page. Their first
instant is 1500-01-01; Psyche and Eros end at 2100-01-01, Nessus and Chariklo a little later. Outside them the body is
refused.

| Body | Number | Path | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `psyche` | 16 | `ephe/ast0/se00016s.se1` | 92405 | `1d77018aa7f3e8ebfe28a3e6a5231bffd7bff2d7447b958bb0a7cacdb3880551` |
| `eros` | 433 | `ephe/ast0/se00433s.se1` | 115837 | `d7612b955e560cebfd3f9fc908223e323a533bfd2d4d8345b2015ee95537e120` |
| `nessus` | 7066 | `ephe/ast7/se07066s.se1` | 17714 | `1be64014ae93546010de9611bb002d0447abc54806047ccad8e1bddbfab4c3e9` |
| `chariklo` | 10199 | `ephe/ast10/se10199s.se1` | 19771 | `c044527745d7c989003f205d5e90ef050c46c272f98ef212f35ccbc46f2a3ba0` |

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
Its `extensions` key holds values for the routes added in 1.1, written by `tests/make_reference_extensions.py` with the
library called directly and, for rising, setting and stations, by a different search method; the tests allow 0.01° or
one second, and compare the dwarf planets with the files above (without them, the refusal by name).

## Deploying on Vercel

Import the repository as a new project, set `CORE_API_KEY` and `AGPL_SOURCE_URL`, and deploy. `vercel.json` routes every
path to `main.py`.
