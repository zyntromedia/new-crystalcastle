# src/agent_validator/schemas/input_models.py
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import Channel, LocalizationDriftType, RiskTier, SourceType

LocaleStr = Annotated[str, Field(pattern=r"^[a-z]{2}-[A-Z]{2}$")]
ClaimValue = str | int | float | bool | None


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class UserContext(StrictModel):
    target_region: LocaleStr | None = None
    channel: Channel | None = None
    risk_tier: RiskTier = RiskTier.MEDIUM


class ValidationPolicy(StrictModel):
    min_confidence_auto_pass: float = Field(default=0.85, ge=0.0, le=1.0)
    strict_compliance_mode: bool = True
    allowed_localization_drift: list[LocalizationDriftType] = Field(
        default_factory=lambda: [
            LocalizationDriftType.LANGUAGE,
            LocalizationDriftType.CURRENCY,
            LocalizationDriftType.DATE_TIME_FORMAT,
            LocalizationDriftType.MEASUREMENT_UNITS,
            LocalizationDriftType.CULTURAL_IDIOM,
        ]
    )


class SourceReference(StrictModel):
    source_id: str = Field(min_length=1)
    source_type: SourceType
    jurisdiction: str | None = None
    version: str | None = None
    uri: str | None = None
    effective_date: date | None = None


class StructuredClaim(StrictModel):
    key: str = Field(min_length=1)
    value: ClaimValue
    unit: str | None = None
    currency: str | None = None


class RegionalCandidate(StrictModel):
    candidate_id: str = Field(min_length=1)
    agent_id: str | None = None
    region: LocaleStr
    jurisdiction: str = Field(min_length=2, max_length=64)
    language: str = Field(min_length=2, max_length=16)
    content: str = Field(min_length=1)
    structured_claims: list[StructuredClaim] = Field(default_factory=list)
    citations: list[SourceReference] = Field(default_factory=list)
    generated_at: datetime | None = None


class ValidationInput(StrictModel):
    request_id: str = Field(min_length=8, max_length=128)
    correlation_id: str | None = Field(default=None, max_length=128)
    submitted_at: datetime
    topic: str = Field(min_length=1, max_length=200)
    user_context: UserContext = Field(default_factory=UserContext)
    validation_policy: ValidationPolicy = Field(default_factory=ValidationPolicy)
    candidate_outputs: list[RegionalCandidate] = Field(min_length=2)
    authoritative_sources: list[SourceReference] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_distinct_regions(self) -> "ValidationInput":
        regions = [c.region for c in self.candidate_outputs]
        if len(set(regions)) < 2:
            msg = "candidate_outputs must span at least 2 distinct regions"
            raise ValueError(msg)
        return self
