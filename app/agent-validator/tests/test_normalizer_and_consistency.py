# tests/test_normalizer_and_consistency.py
from datetime import datetime, timezone
from typing import Any

import pytest

from agent_validator.consistency import DeterministicConsistencyChecker
from agent_validator.normalizer import normalize_candidate_claims
from agent_validator.schemas.enums import (
    CheckStatus,
    DiscrepancyCategory,
    LocalizationDriftType,
    RiskTier,
    Severity,
    ValidationDomain,
)
from agent_validator.schemas.input_models import ValidationInput


def _base_input(
    *,
    th_claims: list[dict[str, Any]],
    sg_claims: list[dict[str, Any]],
    risk_tier: RiskTier = RiskTier.MEDIUM,
    strict_compliance_mode: bool = True,
    allowed_drift: list[LocalizationDriftType] | None = None,
) -> ValidationInput:
    policy_extra: dict[str, Any] = {"strict_compliance_mode": strict_compliance_mode}
    if allowed_drift is not None:
        policy_extra["allowed_localization_drift"] = [d.value for d in allowed_drift]

    return ValidationInput.model_validate(
        {
            "request_id": "req_det_001",
            "submitted_at": datetime(2026, 12, 19, 5, 11, 0, tzinfo=timezone.utc).isoformat(),
            "topic": "policy_terms_comparison",
            "user_context": {
                "target_region": "th-TH",
                "channel": "api",
                "risk_tier": risk_tier.value,
            },
            "validation_policy": policy_extra,
            "candidate_outputs": [
                {
                    "candidate_id": "cand_th",
                    "region": "th-TH",
                    "jurisdiction": "TH",
                    "language": "th",
                    "content": "เงื่อนไขกรมธรรม์สำหรับประเทศไทย",
                    "structured_claims": th_claims,
                },
                {
                    "candidate_id": "cand_sg",
                    "region": "sg-SG",
                    "jurisdiction": "SG",
                    "language": "en",
                    "content": "Policy terms for Singapore",
                    "structured_claims": sg_claims,
                },
            ],
        }
    )


def test_normalize_candidate_claims_canonicalizes_keys_units_and_currencies() -> None:
    payload = _base_input(
        th_claims=[
            {"key": "Cooling-Off  Period", "value": 15, "unit": "days"},
            {"key": "Sum Assured", "value": 1000000, "currency": "฿"},
        ],
        sg_claims=[
            {"key": "cooling_off_period", "value": 15, "unit": "day"},
            {"key": "sum_assured", "value": 1000000, "currency": "THB"},
        ],
    )

    grouped = normalize_candidate_claims(payload.candidate_outputs)

    assert set(grouped.keys()) == {"cooling_off_period", "sum_assured"}
    assert [c.unit for c in grouped["cooling_off_period"]] == ["day", "day"]
    assert [c.currency for c in grouped["sum_assured"]] == ["THB", "THB"]


def test_consistency_checker_pass_when_claims_match() -> None:
    payload = _base_input(
        th_claims=[
            {"key": "cooling_off_days", "value": 15, "unit": "days"},
            {"key": "coverage_limit", "value": 500000, "currency": "฿"},
        ],
        sg_claims=[
            {"key": "Cooling-Off Days", "value": 15, "unit": "day"},
            {"key": "Coverage Limit", "value": 500000, "currency": "THB"},
        ],
    )

    checker = DeterministicConsistencyChecker()
    domain_result, discrepancies = checker.check(payload)

    assert domain_result.domain == ValidationDomain.FACTUAL_CONSISTENCY
    assert domain_result.status == CheckStatus.PASS
    assert domain_result.score == 1.0
    assert discrepancies == []


def test_consistency_checker_unit_and_currency_drift_respects_allowed_localization() -> None:
    allowed_payload = _base_input(
        th_claims=[{"key": "weight_limit", "value": 10, "unit": "kg"}],
        sg_claims=[{"key": "weight_limit", "value": 10, "unit": "lbs"}],
        allowed_drift=[LocalizationDriftType.MEASUREMENT_UNITS],
    )

    checker = DeterministicConsistencyChecker()
    res_allowed, disc_allowed = checker.check(allowed_payload)

    assert res_allowed.status == CheckStatus.PASS
    assert len(disc_allowed) == 1
    assert disc_allowed[0].category == DiscrepancyCategory.FORMATTING_OR_UNIT_DRIFT
    assert disc_allowed[0].is_valid_localization is True
    assert disc_allowed[0].severity == Severity.LOW
    assert disc_allowed[0].values_by_region == {
        "th-TH": "10 kg",
        "sg-SG": "10 lbs",
    }

    disallowed_payload = _base_input(
        th_claims=[{"key": "weight_limit", "value": 10, "unit": "kg"}],
        sg_claims=[{"key": "weight_limit", "value": 10, "unit": "lbs"}],
        allowed_drift=[],
    )
    _, disc_disallowed = checker.check(disallowed_payload)

    assert len(disc_disallowed) == 1
    assert disc_disallowed[0].is_valid_localization is False
    assert disc_disallowed[0].severity == Severity.MEDIUM


@pytest.mark.parametrize(
    ("risk_tier", "strict_mode", "expected_severity"),
    [
        (RiskTier.MEDIUM, True, Severity.HIGH),
        (RiskTier.HIGH, True, Severity.HIGH),
        (RiskTier.REGULATED, True, Severity.CRITICAL),
        (RiskTier.REGULATED, False, Severity.HIGH),
    ],
)
def test_consistency_checker_detects_numeric_mismatch_and_severity(
    risk_tier: RiskTier,
    strict_mode: bool,
    expected_severity: Severity,
) -> None:
    payload = _base_input(
        th_claims=[{"key": "cooling_off_days", "value": 15, "unit": "days"}],
        sg_claims=[{"key": "cooling_off_days", "value": 14, "unit": "days"}],
        risk_tier=risk_tier,
        strict_compliance_mode=strict_mode,
    )

    checker = DeterministicConsistencyChecker()
    domain_result, discrepancies = checker.check(payload)

    assert domain_result.domain == ValidationDomain.FACTUAL_CONSISTENCY
    assert domain_result.status == CheckStatus.FAIL
    assert domain_result.score == 0.0
    assert len(discrepancies) == 1

    item = discrepancies[0]
    assert item.category == DiscrepancyCategory.NUMERICAL_OR_TERM_MISMATCH
    assert item.is_valid_localization is False
    assert item.severity == expected_severity
    assert item.field_or_claim == "cooling_off_days"
    assert item.values_by_region == {
        "th-TH": "15 days",
        "sg-SG": "14 days",
    }
