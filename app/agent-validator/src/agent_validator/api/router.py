# src/agent_validator/api/router.py
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status
from pydantic import BaseModel, Field

from ..audit_chain import ChainVerificationResult, verify_persisted_chain
from ..engine import CrossRegionValidatorEngine
from ..postgres_audit_repo import AuditChainReader
from ..schemas.audit_models import ValidationAuditLog
from ..schemas.input_models import ValidationInput
from .dependencies import get_audit_chain_reader, get_validator_engine
from .exceptions import AuditPersistenceError, UpstreamEvaluatorError, ValidatorDomainError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/validations", tags=["Cross-Region Validation"])


class ChainVerificationResponse(BaseModel):
    chain_key: str
    from_seq: int
    checked_count: int
    is_valid: bool
    errors: list[str] = Field(default_factory=list)

    @classmethod
    def from_result(
        cls,
        *,
        chain_key: str,
        from_seq: int,
        result: ChainVerificationResult,
    ) -> "ChainVerificationResponse":
        return cls(
            chain_key=chain_key,
            from_seq=from_seq,
            checked_count=result.checked_count,
            is_valid=result.is_valid,
            errors=result.errors,
        )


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
        logger.warning(
            "Validation timed out for request_id=%s", effective_payload.request_id
        )
        raise UpstreamEvaluatorError(
            detail="Domain evaluation timed out while checking regional outputs or sources."
        ) from exc
    except OSError as exc:
        logger.exception(
            "Audit persistence error for request_id=%s", effective_payload.request_id
        )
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


@router.get(
    "/audit-chain/verify",
    response_model=ChainVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify audit log SHA-256 hash chain",
    description=(
        "Fetches persisted audit records in sequence order for a chain_key and verifies "
        "per-record digests and previous_audit_hash linkage."
    ),
    responses={
        422: {"description": "Invalid query parameters"},
        503: {"description": "Audit store unavailable"},
    },
)
async def verify_audit_chain(
    response: Response,
    reader: Annotated[AuditChainReader, Depends(get_audit_chain_reader)],
    chain_key: Annotated[str, Query(min_length=1, max_length=128)] = "global",
    from_seq: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> ChainVerificationResponse:
    records = await reader.list_chain_records(
        chain_key=chain_key,
        from_seq=from_seq,
        limit=limit,
    )
    result = verify_persisted_chain(records)
    out = ChainVerificationResponse.from_result(
        chain_key=chain_key,
        from_seq=from_seq,
        result=result,
    )
    response.headers["X-Audit-Chain-Valid"] = "true" if out.is_valid else "false"
    response.headers["X-Audit-Chain-Checked"] = str(out.checked_count)
    return out

# src/agent_validator/api/router.py (verify_audit_chain endpoint)
@router.get(
    "/audit-chain/verify",
    response_model=ChainVerificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify audit log SHA-256 hash chain",
    description=(
        "Fetches persisted audit records in sequence order for a chain_key and verifies "
        "per-record digests and previous_audit_hash linkage, including sliced ranges "
        "starting from from_seq greater than 1."
    ),
    responses={
        422: {"description": "Invalid query parameters"},
        503: {"description": "Audit store unavailable"},
    },
)
async def verify_audit_chain(
    response: Response,
    reader: Annotated[AuditChainReader, Depends(get_audit_chain_reader)],
    chain_key: Annotated[str, Query(min_length=1, max_length=128)] = "global",
    from_seq: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> ChainVerificationResponse:
    initial_previous_hash: str | None = None
    if from_seq > 1:
        initial_previous_hash = await reader.get_previous_hash_before_seq(
            chain_key=chain_key,
            from_seq=from_seq,
        )

    records = await reader.list_chain_records(
        chain_key=chain_key,
        from_seq=from_seq,
        limit=limit,
    )
    result = verify_persisted_chain(
        records,
        initial_previous_hash=initial_previous_hash,
    )
    out = ChainVerificationResponse.from_result(
        chain_key=chain_key,
        from_seq=from_seq,
        result=result,
    )
    response.headers["X-Audit-Chain-Valid"] = "true" if out.is_valid else "false"
    response.headers["X-Audit-Chain-Checked"] = str(out.checked_count)
    return out

