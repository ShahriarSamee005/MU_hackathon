"""Error bodies and codes (SCHEMA.md §4.3). Owner: Person A.

Every error answers {"error": "<CODE>", "message": "<human readable>", "detail": {...}}.

| Situation                                   | HTTP | error               |
|---------------------------------------------|------|---------------------|
| Missing or invalid field                    | 422  | VALIDATION_ERROR    |
| Unknown incident/plan/action/evidence/...   | 404  | NOT_FOUND           |
| Role not permitted                          | 403  | FORBIDDEN           |
| Approval missing                            | 409  | APPROVAL_MISSING    |
| Invalid transition                          | 409  | INVALID_TRANSITION  |
| Recent human change (automatic action)      | 409  | RECENT_HUMAN_CHANGE |
| Self-heal owner conflict                    | 409  | CONTROLLER_CONFLICT |
| Another blocking guard (e.g. insane target) | 409  | GUARD_REFUSED       |  <- proposed addition, see SCHEMA note
| Close without verification                  | 409  | NO_VERIFICATION     |
| AI, telemetry or database unavailable       | 503  | SOURCE_UNAVAILABLE  |
| Replay of an applied action                 | 200  | (original record + "replayed": true) |

The three 409s for "cannot act" are different failures with different remedies, so each has its own code.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.status, self.code, self.message, self.detail = status, code, message, detail or {}

    def body(self) -> dict[str, Any]:
        return {"error": self.code, "message": self.message, "detail": self.detail}


def not_found(kind: str, ident: Any, **detail: Any) -> ApiError:
    """Never substitute a valid identifier: name the unknown one."""
    return ApiError(404, "NOT_FOUND", f"{kind} {ident!r} was not found", {"kind": kind, "id": ident, **detail})


def invalid_transition(current: str, attempted: str, **detail: Any) -> ApiError:
    return ApiError(409, "INVALID_TRANSITION", f"cannot go from {current} to {attempted}",
                    {"current_status": current, "attempted": attempted, **detail})


def forbidden(required_role: str, role: str, **detail: Any) -> ApiError:
    return ApiError(403, "FORBIDDEN", f"role {role!r} may not do this; it needs {required_role}",
                    {"required_role": required_role, "role": role, **detail})


def validation(fields: list[str], message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, {"fields": fields})


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({".".join(str(p) for p in err["loc"] if p != "body") or "(body)" for err in exc.errors()})
        return JSONResponse(status_code=422, content={
            "error": "VALIDATION_ERROR", "message": f"missing or invalid field(s): {', '.join(fields)}",
            "detail": {"fields": fields, "errors": [{"field": ".".join(str(p) for p in e["loc"] if p != "body"),
                                                     "problem": e["msg"]} for e in exc.errors()]}})
