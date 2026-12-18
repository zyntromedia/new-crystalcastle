# src/agent_validator/evaluator.py
from dataclasses import dataclass, field
from uuid import uuid4

from .consistency import DeterministicConsistencyChecker
from .schemas.audit_models import DiscrepancyItem, DomainCheckResult
from .schemas.enums import (
    CheckStatus,
    DiscrepancyCategory,
    RiskTier,
    Severity,
    ValidationDomain,
)
from .schemas.input_models import RegionalCandidate, SourceReference, ValidationInput


def _jurisdiction_matches(source: SourceReference, candidate: RegionalCandidate) -> bool:
    if source.jurisdiction is None:
        return True
    src_jur = source.jurisdiction.strip().upper()
    cand_jur = candidate.jurisdiction.strip().upper()
    return src_jur in {"GLOBAL", "ALL", cand_jur}


@dataclass(slots=True)
class CompositeDomainCheckEvaluator:
    """Combines deterministic claim consistency checks with jurisdiction source grounding."""

    consistency_checker: DeterministicConsistencyChecker = field(
        default_factory=DeterministicConsistencyChecker
    )

    async def evaluate(
        self, payload: ValidationInput
    ) -> tuple[list[DomainCheckResult], list[DiscrepancyItem], list[str]]:
        factual_result, discrepancies = self.consistency_checker.check(payload)
        compliance_result, source_discrepancies, sources_used = self._check_sources(
            payload,
            has_unlocalized_factual_issue=any(
                not d.is_valid_localization for d in discrepancies
            ),
        )

        all_discrepancies = [*discrepancies, *source_discrepancies]
        domain_checks = [factual_result, compliance_result]
        return domain_checks, all_discrepancies, sources_used

    @staticmethod
    def _check_sources(
        payload: ValidationInput,
        *,
        has_unlocalized_factual_issue: bool,
    ) -> tuple[DomainCheckResult, list[DiscrepancyItem], list[str]]:
        authoritative_by_id: dict[str, SourceReference] = {
            src.source_id: src for src in payload.authoritative_sources
        }
        used_source_ids: list[str] = []
        discrepancies: list[DiscrepancyItem] = []

        candidates_with_valid_source = 0
        for candidate in payload.candidate_outputs:
            matching_auth = [
                src
                for src in payload.authoritative_sources
                if _jurisdiction_matches(src, candidate)
            ]

            verified_citations: list[SourceReference] = []
            untrusted_citations: list[str] = []

            for cite in candidate.citations:
                auth_src = authoritative_by_id.get(cite.source_id)
                if auth_src is not None and _jurisdiction_matches(auth_src, candidate):
                    verified_citations.append(auth_src)
                    if auth_src.source_id not in used_source_ids:
                        used_source_ids.append(auth_src.source_id)
                else:
                    untrusted_citations.append(cite.source_id)

            if verified_citations or matching_auth:
                candidates_with_valid_source += 1
                for src in matching_auth:
                    if src.source_id not in used_source_ids:
                        used_source_ids.append(src.source_id)

            if untrusted_citations and payload.validation_policy.strict_compliance_mode:
                severity = (
                    Severity.HIGH
                    if payload.user_context.risk_tier in {RiskTier.HIGH, RiskTier.REGULATED}
                    else Severity.MEDIUM
                )
                discrepancies.append(
                    DiscrepancyItem(
                        discrepancy_id=f"disc_{uuid4().hex[:12]}",
                        category=DiscrepancyCategory.MISSING_MANDATORY_DISCLOSURE,
                        severity=severity,
                        is_valid_localization=False,
                        field_or_claim="citations",
                        values_by_region={candidate.region: ", ".join(untrusted_citations)},
                        summary=(
                            f"Candidate '{candidate.candidate_id}' in {candidate.region} "
                            f"cites unverified or jurisdiction-mismatched sources: {untrusted_citations}."
                        ),
                    )
                )

        total_candidates = max(len(payload.candidate_outputs), 1)
        grounding_score = round(candidates_with_valid_source / total_candidates, 4)

        if not payload.authoritative_sources and all(
            not c.citations for c in payload.candidate_outputs
        ):
            status = CheckStatus.WARN if has_unlocalized_factual_issue else CheckStatus.PASS
            notes = "No authoritative_sources or candidate citations provided."
        elif discrepancies:
            status = CheckStatus.FAIL
            notes = (
                f"Source grounding found {len(discrepancies)} citation/jurisdiction issue(s) "
                f"across {total_candidates} region(s)."
            )
        else:
            status = CheckStatus.PASS
            notes = (
                f"Authoritative sources verified for {candidates_with_valid_source}/"
                f"{total_candidates} regional candidate(s)."
            )

        return (
            DomainCheckResult(
                domain=ValidationDomain.LOCAL_LAWS_AND_COMPLIANCE,
                status=status,
                score=grounding_score,
                notes=notes,
            ),
            discrepancies,
            used_source_ids,
        )
.
