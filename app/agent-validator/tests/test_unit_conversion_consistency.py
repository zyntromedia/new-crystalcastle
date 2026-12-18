# tests/test_unit_conversion_consistency.py
from datetime import datetime, timezone
from typing import Any

import pytest

from agent_validator.consistency import DeterministicConsistencyChecker
from agent_validator.normalizer import convert_quantity
from agent_validator.schemas.enums import (
    CheckStatus,
    DiscrepancyCategory,
    LocalizationDriftType,
    RiskTier,
    Severity,
    ValidationDomain,
)
from agent_validator.schemas.input_models import ValidationInput


def _make_validation_input(
    *,
    th_claims: list[dict[str, Any]],
    sg_claims: list[dict[str, Any]],
    risk_tier: RiskTier = RiskTier.MEDIUM,
    strict_compliance_mode: bool = True,
    allowed_drift: list[LocalizationDriftType] | None = None,
) -> ValidationInput:
    policy: dict[str, Any] = {"strict_compliance_mode": strict_compliance_mode}
    if allowed_drift is not None:
        policy["allowed_localization_drift"] = [d.value for d in allowed_drift]

    return ValidationInput.model_validate(
        {
            "request_id": "req_unit_conv_001",
            "submitted_at": datetime(2026, 12, 19, 5, 14, 0, tzinfo=timezone.utc).isoformat(),
            "topic": "quantitative_unit_normalization",
            "user_context": {
                "target_region": "th-TH",
                "channel": "api",
                "risk_tier": risk_tier.value,
            },
            "validation_policy": policy,
            "candidate_outputs": [
                {
                    "candidate_id": "cand_th",
                    "region": "th-TH",
                    "jurisdiction": "TH",
                    "language": "th",
                    "content": "ข้อมูลสำหรับประเทศไทย",
                    "structured_claims": th_claims,
                },
                {
                    "candidate_id": "cand_sg",
                    "region": "sg-SG",
                    "jurisdiction": "SG",
                    "language": "en",
                    "content": "Data for Singapore",
                    "structured_claims": sg_claims,
                },
            ],
        }
    )


def test_convert_quantity_14_days_equals_2_weeks() -> None:
    day_val, day_dim, day_unit = convert_quantity(14, "day")
    week_val, week_dim, week_unit = convert_quantity(2, "week")

    assert day_dim == "duration"
    assert week_dim == "duration"
    assert day_unit == "second"
    assert week_unit == "second"
    assert day_val == 14 * 86400.0
    assert week_val == 2 * 604800.0
    assert day_val == week_val


def test_convert_quantity_kg_and_lb() -> None:
    kg_val, kg_dim, kg_unit = convert_quantity(1, "kilogram")
    lb_val, lb_dim, lb_unit = convert_quantity(1, "pound")

    assert kg_dim == "mass"
    assert lb_dim == "mass"
    assert kg_unit == "gram"
    assert lb_unit == "gram"
    assert kg_val == 1000.0
    assert lb_val == pytest.approx(453.59237, rel=1e-7)


def test_consistency_14_days_vs_2_weeks_with_allowed_unit_drift() -> None:
    payload = _make_validation_input(
        th_claims=[{"key": "free_look_period", "value": 14, "unit": "day"}],
        sg_claims=[{"key": "free_look_period", "value": 2, "unit": "week"}],
        allowed_drift=[LocalizationDriftType.MEASUREMENT_UNITS],
    )

    checker = DeterministicConsistencyChecker()
    domain_res, discrepancies = checker.check(payload)

    assert domain_res.domain == ValidationDomain.FACTUAL_CONSISTENCY
    assert domain_res.status == CheckStatus.PASS
    assert domain_res.score == 0.0
    assert len(discrepancies) == 1

    disc = discrepancies[0]
    assert disc.category == DiscrepancyCategory.FORMATTING_OR_UNIT_DRIFT
    assert disc.is_valid_localization is True
    assert disc.severity == Severity.LOW
    assert disc.values_by_region == {
        "th-TH": "14 day",
        "sg-SG": "2 week",
    }


def test_consistency_kg_vs_lb_equivalent_mass_passes_with_allowed_drift() -> None:
    payload = _make_validation_input(
        th_claims=[{"key": "parcel_limit", "value": 0.45359237, "unit": "kg"}],
        sg_claims=[{"key": "parcel_limit", "value": 1, "unit": "lb"}],
        allowed_drift=[LocalizationDriftType.MEASUREMENT_UNITS],
    )

    checker = DeterministicConsistencyChecker()
    domain_res, discrepancies = checker.check(payload)

    assert domain_res.status == CheckStatus.PASS
    assert len(discrepancies) == 1
    assert discrepancies[0].category == DiscrepancyCategory.FORMATTING_OR_UNIT_DRIFT
    assert discrepancies[0].is_valid_localization is True


def test_consistency_10_kg_vs_10_lb_detects_numerical_mismatch() -> None:
    payload = _make_validation_input(
        th_claims=[{"key": "cargo_weight_limit", "value": 10, "unit": "kg"}],
        sg_claims=[{"key": "cargo_weight_limit", "value": 10, "unit": "lb"}],
        risk_tier=RiskTier.HIGH,
        strict_compliance_mode=True,
        allowed_drift=[LocalizationDriftType.MEASUREMENT_UNITS],
    )

    checker = DeterministicConsistencyChecker()
    domain_res, discrepancies = checker.check(payload)

    assert domain_res.status == CheckStatus.FAIL
    assert domain_res.score == 0.0
    assert len(discrepancies) == 1

    disc = discrepancies[0]
    assert disc.category == DiscrepancyCategory.NUMERICAL_OR_TERM_MISMATCH
    assert disc.is_valid_localization is False
    assert disc.severity == Severity.HIGH
    assert disc.values_by_region == {
        "th-TH": "10 kg",
        "sg-SG": "10 lb",
    }
