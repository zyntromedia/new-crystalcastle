# src/agent_validator/engine.py
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from .audit import AuditRepository, compute_audit_hash
from .schemas.audit_models import (
    ConfidenceBreakdown,
    DiscrepancyItem,
    DomainCheckResult,
    IntegrityProof,
    OutputSnapshot,
    ResolutionRecord,
    ValidationAuditLog,
)
from .schemas.enums import (
    CheckStatus,
    HashAlgorithm,
    ResolutionAction,
    RiskTier,
    Severity,
    ValidationDecision,
    ValidationDomain,
)
from .schemas.input_models import ValidationInput


class DomainCheckEvaluator(Protocol):
    async def evaluate(
        self, payload: ValidationInput
    ) -> tuple[list[DomainCheckResult], list[DiscrepancyItem], list[str]]: ...


@dataclass(slots=True)
class CrossRegionValidatorEngine:
    evaluator: DomainCheckEvaluator
    audit_repo: AuditRepository
    validator_version: str = "agent-validator-v1.0.0"

    async def validate(self, payload: ValidationInput) -> ValidationAuditLog:
        domain_checks, discrepancies, sources_used = await self.evaluator.evaluate(payload)

        has_critical = any(
            d.severity == Severity.CRITICAL and not d.is_valid_localization
            for d in discrepancies
        )
        has_unresolved_blocker = any(
            d.severity in {Severity.HIGH, Severity.CRITICAL} and not d.is_valid_localization
            for d in discrepancies
        )
        has_localized_diff = any(d.is_valid_localization for d in discrepancies)

        breakdown = self._compute_breakdown(domain_checks, discrepancies)
        confidence_score = round(
            0.40 * breakdown.cross_region_agreement
            + 0.30 * breakdown.source_grounding_score
            + 0.30 * breakdown.policy_rule_pass_rate,
            4,
        )

        decision, action = self._decide(
            payload=payload,
            confidence_score=confidence_score,
            has_critical=has_critical,
            has_unresolved_blocker=has_unresolved_blocker,
            has_localized_diff=has_localized_diff,
        )

        selected = self._select_candidate(payload)
        now = datetime.now(UTC)
        prev_hash = await self.audit_repo.get_latest_hash()

        draft_dict = {
            "audit_id": f"aud_{uuid4().hex[:16]}",
            "request_id": payload.request_id,
            "recorded_at": now.isoformat(),
            "validator_version": self.validator_version,
            "regions_compared": [c.region for c in payload.candidate_outputs],
            "decision": decision.value,
            "confidence_score": confidence_score,
            "confidence_breakdown": breakdown.model_dump(),
            "domain_checks": [dc.model_dump() for dc in domain_checks],
            "discrepancies": [item.model_dump() for item in discrepancies],
            "resolution": {
                "action_taken": action.value,
                "authoritative_sources_used": sources_used,
                "reviewer": None,
            },
            "output_snapshot": {
                "selected_candidate_id": None if decision == ValidationDecision.BLOCKED else selected.candidate_id,
                "final_response_text": None if decision == ValidationDecision.BLOCKED else selected.content,
                "was_redacted_or_modified": False,
            },
            "integrity": {
                "hash_algorithm": HashAlgorithm.SHA_256.value,
                "record_hash": "0" * 64,
                "previous_audit_hash": prev_hash,
                "retention_until": None,
            },
        }
        draft_dict["integrity"]["record_hash"] = compute_audit_hash(draft_dict)

        audit_log = ValidationAuditLog(
            audit_id=draft_dict["audit_id"],
            request_id=payload.request_id,
            recorded_at=now,
            validator_version=self.validator_version,
            regions_compared=[c.region for c in payload.candidate_outputs],
            decision=decision,
            confidence_score=confidence_score,
            confidence_breakdown=breakdown,
            domain_checks=domain_checks,
            discrepancies=discrepancies,
            resolution=ResolutionRecord(
                action_taken=action,
                authoritative_sources_used=sources_used,
            ),
            output_snapshot=OutputSnapshot(
                selected_candidate_id=draft_dict["output_snapshot"]["selected_candidate_id"],
                final_response_text=draft_dict["output_snapshot"]["final_response_text"],
                was_redacted_or_modified=False,
            ),
            integrity=IntegrityProof(
                hash_algorithm=HashAlgorithm.SHA_256,
                record_hash=draft_dict["integrity"]["record_hash"],
                previous_audit_hash=prev_hash,
            ),
        )
        await self.audit_repo.append(audit_log)
        return audit_log

    @staticmethod
    def _compute_breakdown(
        domain_checks: list[DomainCheckResult],
        discrepancies: list[DiscrepancyItem],
    ) -> ConfidenceBreakdown:
        total = max(len(domain_checks), 1)
        passed = sum(1 for c in domain_checks if c.status == CheckStatus.PASS)
        policy_pass_rate = round(passed / total, 4)

        unlocalized_issues = [d for d in discrepancies if not d.is_valid_localization]
        agreement = max(0.0, round(1.0 - 0.25 * len(unlocalized_issues), 4))

        factual_check = next(
            (c for c in domain_checks if c.domain == ValidationDomain.FACTUAL_CONSISTENCY),
            None,
        )
        grounding = factual_check.score if (factual_check and factual_check.score is not None) else policy_pass_rate
        return ConfidenceBreakdown(
            cross_region_agreement=agreement,
            source_grounding_score=round(grounding, 4),
            policy_rule_pass_rate=policy_pass_rate,
        )

    @staticmethod
    def _decide(
        payload: ValidationInput,
        confidence_score: float,
        has_critical: bool,
        has_unresolved_blocker: bool,
        has_localized_diff: bool,
    ) -> tuple[ValidationDecision, ResolutionAction]:
        if has_critical and payload.validation_policy.strict_compliance_mode:
            return ValidationDecision.BLOCKED, ResolutionAction.REJECTED_AND_BLOCKED

        high_risk = payload.user_context.risk_tier in {RiskTier.HIGH, RiskTier.REGULATED}
        if has_unresolved_blocker or (
            confidence_score < payload.validation_policy.min_confidence_auto_pass and high_risk
        ):
            return ValidationDecision.ESCALATED_FOR_REVIEW, ResolutionAction.ROUTED_TO_HUMAN_REVIEWER

        if confidence_score < payload.validation_policy.min_confidence_auto_pass:
            return ValidationDecision.ESCALATED_FOR_REVIEW, ResolutionAction.ROUTED_TO_HUMAN_REVIEWER

        if has_localized_diff:
            return ValidationDecision.APPROVED_WITH_LOCALIZATION, ResolutionAction.LOCALIZED_PASS

        return ValidationDecision.APPROVED, ResolutionAction.AUTO_PASS

    @staticmethod
    def _select_candidate(payload: ValidationInput):
        target = payload.user_context.target_region
        if target:
            for candidate in payload.candidate_outputs:
                if candidate.region == target:
                    return candidate
        return payload.candidate_outputs[0]
