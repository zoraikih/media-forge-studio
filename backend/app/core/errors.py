"""Application errors and consistent JSON error responses."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


def error_body(code: str, message: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def not_found(what: str, ident: str) -> AppError:
    return AppError("not_found", f"{what} not found", 404, {"id": ident})


def unauthorized(detail: str = "Missing or invalid credentials") -> AppError:
    return AppError("unauthorized", detail, 401)


def bad_request(message: str, details: Any = None) -> AppError:
    return AppError("bad_request", message, 400, details)


def conflict(message: str, details: Any = None) -> AppError:
    return AppError("conflict", message, 409, details)


def payload_too_large(message: str, details: Any = None) -> AppError:
    return AppError("payload_too_large", message, 413, details)


def unsupported_media(message: str, details: Any = None) -> AppError:
    return AppError("unsupported_media", message, 415, details)


def validation_error(message: str, details: Any = None) -> AppError:
    return AppError("validation_error", message, 422, details)


def register_exception_handlers(app) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code,
                            content=error_body(exc.code, exc.message, exc.details))

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(status_code=exc.status_code,
                            content=error_body("http_error", str(exc.detail)), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]}
                   for item in exc.errors()]
        return JSONResponse(status_code=422,
                            content=error_body("validation_error", "Request validation failed", details))

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("mediaforge.errors").exception("unhandled error")
        return JSONResponse(status_code=500,
                            content=error_body("internal_error", "Internal server error"))
