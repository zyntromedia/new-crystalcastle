# src/agent_validator/api/exceptions.py
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ValidatorDomainError(Exception):
    """Base error for validation orchestration failures."""

    def __init__(
        self,
        *,
        detail: str,
        title: str = "Validation Error",
        status_code: int = 422,
        error_code: str = "VALIDATOR_ERROR",
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.title = title
        self.status_code = status_code
        self.error_code = error_code


class AuditChainConflictError(ValidatorDomainError):
    """Raised when audit log hash chaining or persistence encounters a conflict."""

    def __init__(self, detail: str = "Audit log chain integrity conflict") -> None:
        super().__init__(
            detail=detail,
            title="Audit Chain Conflict",
            status_code=409,
            error_code="AUDIT_CHAIN_CONFLICT",
        )


class UpstreamEvaluatorError(ValidatorDomainError):
    """Raised when domain evaluation or authoritative source lookup fails."""

    def __init__(self, detail: str = "Upstream evaluation engine unavailable") -> None:
        super().__init__(
            detail=detail,
            title="Upstream Evaluator Error",
            status_code=502,
            error_code="UPSTREAM_EVALUATOR_ERROR",
        )


class AuditPersistenceError(ValidatorDomainError):
    """Raised when persisting the immutable audit record fails."""

    def __init__(self, detail: str = "Failed to persist validation audit log") -> None:
        super().__init__(
            detail=detail,
            title="Audit Persistence Error",
            status_code=503,
            error_code="AUDIT_PERSISTENCE_ERROR",
        )


def _problem_response(
    *,
    request: Request,
    status_code: int,
    title: str,
    detail: str,
    error_code: str,
    extra: dict[str, object] | None = None,
) -> JSONResponse:
    body: dict[str, object] = {
        "type": f"https://schemas.agent-validator.local/errors/{error_code.lower()}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": str(request.url.path),
        "code": error_code,
    }
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ValidatorDomainError)
    async def handle_validator_domain_error(
        request: Request, exc: ValidatorDomainError
    ) -> JSONResponse:
        return _problem_response(
            request=request,
            status_code=exc.status_code,
            title=exc.title,
            detail=exc.detail,
            error_code=exc.error_code,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Log exc via structured logger in production; avoid leaking internal details.
        _ = exc
        return _problem_response(
            request=request,
            status_code=500,
            title="Internal Server Error",
            detail="An unexpected error occurred while processing the validation request.",
            error_code="INTERNAL_SERVER_ERROR",
        )
