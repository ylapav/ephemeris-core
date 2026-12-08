# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""HTTP interface."""

import hmac
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from ephemeris_core import calc
from ephemeris_core.config import get_settings
from ephemeris_core.errors import CoreError
from ephemeris_core.schemas import (
    AyanamsaRequest,
    BatchRequest,
    EclipsesRequest,
    FindLongitudeRequest,
    FixedStarsRequest,
    HousesRequest,
    PositionsRequest,
    RiseSetRequest,
    SiderealTimeRequest,
    StationsRequest,
)
from ephemeris_core.session import engine_info, ephemeris_files_loaded, ephemeris_session

VERSION = "1.1.0"
LICENSE_ID = "AGPL-3.0-or-later"
COPYRIGHT = [
    "ephemeris-core: Copyright (C) 2026 Pavel Ylänne, AGPL-3.0-or-later",
    "Swiss Ephemeris: Copyright (C) Astrodienst AG, Switzerland, AGPL-3.0",
    "pyswisseph: Copyright (C) Stanislas Marquis, AGPL-3.0",
]

app = FastAPI(title="ephemeris-core", version=VERSION, license_info={"name": LICENSE_ID})


def source_header_value() -> str:
    return get_settings().source_url or "see /source"


@app.middleware("http")
async def add_source_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Source-Code"] = source_header_value()
    return response


def error_response(status: int, code: str, message: str, details: object = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"ok": False, "error": {"code": code, "message": message, "details": details or {}}},
        headers={"X-Source-Code": source_header_value()},
    )


@app.exception_handler(CoreError)
async def core_error_handler(request: Request, exc: CoreError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [{"loc": [str(part) for part in item["loc"]], "message": item["msg"]} for item in exc.errors()]
    return error_response(400, "INVALID_INPUT", "Invalid request", details)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = {401: "UNAUTHORIZED", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
    return error_response(exc.status_code, code, str(exc.detail))


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return error_response(500, "INTERNAL_ERROR", "Internal error", {"error_id": str(uuid4())})


def require_api_key(authorization: str | None = Header(default=None)) -> None:
    expected = get_settings().api_key
    if not expected or not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    supplied = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Unauthorized")


protected = [Depends(require_api_key)]


def run(operation, request) -> dict[str, object]:
    with ephemeris_session():
        result = operation(request)
    return {**result, "engine": engine_info()}


@app.get("/health")
def health() -> dict[str, object]:
    loaded = ephemeris_files_loaded()
    return {
        "ok": loaded,
        "service": "ephemeris-core",
        "version": VERSION,
        "engine": engine_info(),
        "ephemeris_path": get_settings().ephemeris_path,
    }


@app.get("/source")
def source() -> dict[str, object]:
    return {
        "license": LICENSE_ID,
        "source_code_url": get_settings().source_url or None,
        "copyright": COPYRIGHT,
    }


@app.post("/v1/positions", dependencies=protected)
def positions(request: PositionsRequest) -> dict[str, object]:
    return run(calc.positions, request)


@app.post("/v1/houses", dependencies=protected)
def houses(request: HousesRequest) -> dict[str, object]:
    return run(calc.houses, request)


@app.post("/v1/sidereal-time", dependencies=protected)
def sidereal_time(request: SiderealTimeRequest) -> dict[str, object]:
    return run(calc.sidereal_time, request)


@app.get("/v1/ayanamsa", dependencies=protected)
def ayanamsa(jd_ut: float = Query(), mode: str = "lahiri") -> dict[str, object]:
    try:
        request = AyanamsaRequest(jd_ut=jd_ut, mode=mode)
    except ValidationError as exc:
        raise CoreError("INVALID_INPUT", "Invalid request", status=400) from exc
    return run(calc.ayanamsa, request)


@app.post("/v1/find-longitude", dependencies=protected)
def find_longitude(request: FindLongitudeRequest) -> dict[str, object]:
    return run(calc.find_longitude, request)


@app.post("/v1/fixed-stars", dependencies=protected)
def fixed_stars(request: FixedStarsRequest) -> dict[str, object]:
    return run(calc.fixed_stars, request)


@app.post("/v1/eclipses", dependencies=protected)
def eclipses(request: EclipsesRequest) -> dict[str, object]:
    return run(calc.eclipses, request)


@app.post("/v1/rise-set", dependencies=protected)
def rise_set(request: RiseSetRequest) -> dict[str, object]:
    return run(calc.rise_set, request)


@app.post("/v1/stations", dependencies=protected)
def stations(request: StationsRequest) -> dict[str, object]:
    return run(calc.stations, request)


@app.post("/v1/batch", dependencies=protected)
def batch(request: BatchRequest) -> dict[str, object]:
    """Run several operations in order, in one ephemeris session.

    Each operation succeeds or fails on its own.
    """
    results: list[dict[str, object]] = []
    with ephemeris_session():
        for operation in request.operations:
            try:
                results.append({"ok": True, "op": operation.op, "result": calc.OPERATIONS[operation.op](operation)})
            except CoreError as exc:
                error = {"code": exc.code, "message": exc.message, "details": exc.details}
                results.append({"ok": False, "op": operation.op, "error": error})
    return {"results": results, "engine": engine_info()}
