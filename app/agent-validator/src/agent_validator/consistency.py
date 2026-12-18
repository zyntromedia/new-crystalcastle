# src/agent_validator/consistency.py
from dataclasses import dataclass
from uuid import uuid4

from .normalizer import NormalizedClaim, normalize_candidate_claims
from .schemas.audit_models import DiscrepancyItem, DomainCheckResult
from .schemas.enums import (
    CheckStatus,
    DiscrepancyCategory,
    LocalizationDriftType,
    RiskTier,
    Severity,
    ValidationDomain,
)
from .schemas.input_models import ClaimValue, ValidationInput


def _is_numeric(val: ClaimValue) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _format_region_display(claim: NormalizedClaim) -> ClaimValue:
    if claim.raw_unit:
        return f"{claim.raw_value} {claim.raw_unit}"
    if claim.raw_currency:
        return f"{claim.raw_value} {claim.raw_currency}"
    return claim.raw_value


@dataclass(slots=True)
class DeterministicConsistencyChecker:
    """Deterministic cross-region evaluator for structured_claims."""

    def check(self, payload: ValidationInput) -> tuple[DomainCheckResult, list[DiscrepancyItem]]:
        grouped = normalize_candidate_claims(payload.candidate_outputs)
        if not grouped:
            return (
                DomainCheckResult(
                    domain=ValidationDomain.FACTUAL_CONSISTENCY,
                    status=CheckStatus.SKIPPED,
                    score=None,
                    notes="No structured_claims provided for deterministic comparison.",
                ),
                [],
            )

        discrepancies: list[DiscrepancyItem] = []
        allowed_drift = set(payload.validation_policy.allowed_localization_drift)
        strict_mode = payload.validation_policy.strict_compliance_mode
        risk_tier = payload.user_context.risk_tier

        total_keys = len(grouped)
        consistent_keys = 0

        for key in sorted(grouped.keys()):
            claims = grouped[key]
            key_has_issue = False

            units = {c.unit for c in claims if c.unit is not None}
            currencies = {c.currency for c in claims if c.currency is not None}

            if len(units) > 1 or len(currencies) > 1:
                key_has_issue = True
                unit_allowed = (
                    LocalizationDriftType.MEASUREMENT_UNITS in allowed_drift
                    if len(units) > 1
                    else True
                )
                curr_allowed = (
                    LocalizationDriftType.CURRENCY in allowed_drift
                    if len(currencies) > 1
                    else True
                )
                is_valid_loc = unit_allowed and curr_allowed
                discrepancies.append(
                    DiscrepancyItem(
                        discrepancy_id=f"disc_{uuid4().hex[:12]}",
                        category=DiscrepancyCategory.FORMATTING_OR_UNIT_DRIFT,
                        severity=Severity.LOW if is_valid_loc else Severity.MEDIUM,
                        is_valid_localization=is_valid_loc,
                        field_or_claim=key,
                        values_by_region={c.region: _format_region_display(c) for c in claims},
                        summary=(
                            f"Unit or currency differs across regions for claim '{key}' "
                            f"(units={sorted(units)}, currencies={sorted(currencies)})."
                        ),
                    )
                )

            distinct_values = {c.value for c in claims}
            if len(distinct_values) > 1:
                key_has_issue = True
                has_numeric = any(_is_numeric(c.value) for c in claims)
                category = (
                    DiscrepancyCategory.NUMERICAL_OR_TERM_MISMATCH
                    if has_numeric
                    else DiscrepancyCategory.FACTUAL_CONTRADICTION
                )
                severity = self._severity_for_mismatch(
                    risk_tier=risk_tier,
                    strict_mode=strict_mode,
                    has_numeric=has_numeric,
                )
                discrepancies.append(
                    DiscrepancyItem(
                        discrepancy_id=f"disc_{uuid4().hex[:12]}",
                        category=category,
                        severity=severity,
                        is_valid_localization=False,
                        field_or_claim=key,
                        values_by_region={c.region: _format_region_display(c) for c in claims},
                        summary=(
                            f"Conflicting values across regions for structured claim '{key}'."
                        ),
                    )
                )

            if not key_has_issue:
                consistent_keys += 1

        score = round(consistent_keys / total_keys, 4)
        has_unlocalized = any(not d.is_valid_localization for d in discrepancies)

        if not discrepancies:
            status = CheckStatus.PASS
            notes = f"All {total_keys} structured claims are consistent across regions."
        elif not has_unlocalized:
            status = CheckStatus.PASS
            notes = (
                f"All {total_keys} structured claims match in value; "
                "unit/currency differences are permitted localizations."
            )
        else:
            status = CheckStatus.FAIL
            notes = (
                f"{total_keys - consistent_keys} of {total_keys} structured claim keys "
                "have cross-region discrepancies."
            )

        return (
            DomainCheckResult(
                domain=ValidationDomain.FACTUAL_CONSISTENCY,
                status=status,
                score=score,
                notes=notes,
            ),
            discrepancies,
        )

    @staticmethod
    def _severity_for_mismatch(
        *,
        risk_tier: RiskTier,
        strict_mode: bool,
        has_numeric: bool,
    ) -> Severity:
        if risk_tier == RiskTier.REGULATED and strict_mode and has_numeric:
            return Severity.CRITICAL
        if risk_tier in {RiskTier.HIGH, RiskTier.REGULATED} or has_numeric:
            return Severity.HIGH
        return Severity.MEDIUM
.
# src/agent_validator/consistency.py (key comparison block)
            dimensions = {c.dimension for c in claims if c.dimension is not None}
            if len(dimensions) > 1:
                key_has_issue = True
                discrepancies.append(
                    DiscrepancyItem(
                        discrepancy_id=f"disc_{uuid4().hex[:12]}",
                        category=DiscrepancyCategory.FACTUAL_CONTRADICTION,
                        severity=self._severity_for_mismatch(
                            risk_tier=risk_tier,
                            strict_mode=strict_mode,
                            has_numeric=True,
                        ),
                        is_valid_localization=False,
                        field_or_claim=key,
                        values_by_region={c.region: _format_region_display(c) for c in claims},
                        summary=(
                            f"Incompatible measurement dimensions across regions for claim '{key}': "
                            f"{sorted(dimensions)}."
                        ),
                    )
                )
            else:
                distinct_values = {c.canonical_value for c in claims}
                if len(distinct_values) > 1:
                    key_has_issue = True
                    has_numeric = any(_is_numeric(c.canonical_value) for c in claims)
                    category = (
                        DiscrepancyCategory.NUMERICAL_OR_TERM_MISMATCH
                        if has_numeric
                        else DiscrepancyCategory.FACTUAL_CONTRADICTION
                    )
                    severity = self._severity_for_mismatch(
                        risk_tier=risk_tier,
                        strict_mode=strict_mode,
                        has_numeric=has_numeric,
                    )
                    discrepancies.append(
                        DiscrepancyItem(
                            discrepancy_id=f"disc_{uuid4().hex[:12]}",
                            category=category,
                            severity=severity,
                            is_valid_localization=False,
                            field_or_claim=key,
                            values_by_region={c.region: _format_region_display(c) for c in claims},
                            summary=(
                                f"Conflicting values across regions for structured claim '{key}'."
                            ),
                        )
                    )
