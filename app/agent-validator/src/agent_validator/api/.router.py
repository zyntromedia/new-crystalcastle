# src/agent_validator/api/router.py
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status

from ..engine import CrossRegionValidatorEngine
from ..schemas.audit_models import ValidationAuditLog
from ..schemas.input_models import ValidationInput
from .dependencies import get_validator_engine
from .exceptions import AuditPersistenceError, UpstreamEvaluatorError, ValidatorDomainError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/validations", tags=["Cross-Region Validation"])


@router.post(
    "",
    response_model=ValidationAuditLog,
    status_code=status.HTTP_200_OK,
    summary="Validate candidate outputs across regions",
    description=(
        "Compares candidate outputs across two or more regions for factual consistency, "
        "localization, cultural norms, and regulatory compliance, returning an immutable "
        "ValidationAuditLog."
    ),
    responses={
        409: {"description": "Audit hash chain conflict"},
        422: {"description": "Schema validation error"},
        502: {"description": "Upstream evaluator failure"},
        503: {"description": "Audit persistence or service unavailable"},
    },
)
async def create_validation(
    payload: ValidationInput,
    response: Response,
    engine: Annotated[CrossRegionValidatorEngine, Depends(get_validator_engine)],
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> ValidationAuditLog:
    effective_payload = (
        payload.model_copy(update={"correlation_id": x_correlation_id})
        if (payload.correlation_id is None and x_correlation_id)
        else payload
    )

    try:
        audit_log = await engine.validate(effective_payload)
    except ValidatorDomainError:
        raise
    except TimeoutError as exc:
        logger.warning("Validation timed out for request_id=%s", effective_payload.request_id)
        raise UpstreamEvaluatorError(
            detail="Domain evaluation timed out while checking regional outputs or sources."
        ) from exc
    except OSError as exc:
        logger.exception("Audit persistence error for request_id=%s", effective_payload.request_id)
        raise AuditPersistenceError() from exc
    except Exception as exc:
        logger.exception(
            "Evaluator failure for request_id=%s", effective_payload.request_id
        )
        raise UpstreamEvaluatorError(
            detail="Failed to evaluate candidate outputs across regions."
        ) from exc

    response.headers["X-Audit-Id"] = audit_log.audit_id
    response.headers["X-Validation-Decision"] = audit_log.decision.value
    response.headers["X-Confidence-Score"] = str(audit_log.confidence_score)
    return audit_log
