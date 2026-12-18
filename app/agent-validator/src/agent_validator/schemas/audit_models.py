# src/agent_validator/schemas/audit_models.py
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from .enums import (
    CheckStatus,
    DiscrepancyCategory,
    HashAlgorithm,
    ResolutionAction,
    Severity,
    ValidationDecision,
    ValidationDomain,
)
from .input_models import ClaimValue, LocaleStr, StrictModel

HexDigestStr = Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64,128}$")]


class ConfidenceBreakdown(StrictModel):
    cross_region_agreement: float = Field(ge=0.0, le=1.0)
    source_grounding_score: float = Field(ge=0.0, le=1.0)
    policy_rule_pass_rate: float = Field(ge=0.0, le=1.0)


class DomainCheckResult(StrictModel):
    domain: ValidationDomain
    status: CheckStatus
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    notes: str | None = Field(default=None, max_length=1000)


class DiscrepancyItem(StrictModel):
    discrepancy_id: str = Field(min_length=1)
    category: DiscrepancyCategory
    severity: Severity
    is_valid_localization: bool
    field_or_claim: str | None = None
    values_by_region: dict[str, ClaimValue] = Field(default_factory=dict)
    summary: str = Field(min_length=1, max_length=1000)


class ReviewerInfo(StrictModel):
    actor_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    justification: str = Field(min_length=1)
    reviewed_at: datetime


class ResolutionRecord(StrictModel):
    action_taken: ResolutionAction
    authoritative_sources_used: list[str] = Field(default_factory=list)
    reviewer: ReviewerInfo | None = None


class OutputSnapshot(StrictModel):
    selected_candidate_id: str | None = None
    final_response_text: str | None = None
    was_redacted_or_modified: bool = False


class IntegrityProof(StrictModel):
    hash_algorithm: HashAlgorithm = HashAlgorithm.SHA_256
    record_hash: HexDigestStr
    previous_audit_hash: HexDigestStr | None = None
    retention_until: date | None = None


class ValidationAuditLog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    audit_id: str = Field(min_length=8, max_length=128)
    request_id: str = Field(min_length=8, max_length=128)
    recorded_at: datetime
    validator_version: str = Field(min_length=1)
    regions_compared: list[LocaleStr] = Field(min_length=2)
    decision: ValidationDecision
    confidence_score: float = Field(ge=0.0, le=1.0)
    confidence_breakdown: ConfidenceBreakdown | None = None
    domain_checks: list[DomainCheckResult] = Field(min_length=1)
    discrepancies: list[DiscrepancyItem] = Field(default_factory=list)
    resolution: ResolutionRecord | None = None
    output_snapshot: OutputSnapshot | None = None
    integrity: IntegrityProof
