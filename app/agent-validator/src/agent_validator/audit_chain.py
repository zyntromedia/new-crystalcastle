# src/agent_validator/audit_chain.py
import hashlib
from dataclasses import dataclass
from typing import Any

from .audit import compute_audit_hash
from .schemas.audit_models import IntegrityProof, ValidationAuditLog
from .schemas.enums import HashAlgorithm


def lock_key_for_chain(chain_key: str) -> int:
    """Derive a deterministic signed 64-bit integer for pg_advisory_xact_lock."""
    digest = hashlib.blake2b(chain_key.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def seal_audit_log(
    log: ValidationAuditLog,
    *,
    previous_audit_hash: str | None,
    algorithm: HashAlgorithm = HashAlgorithm.SHA_256,
) -> ValidationAuditLog:
    """Return a new ValidationAuditLog sealed with previous_audit_hash and recomputed record_hash."""
    raw = log.model_dump(mode="json")
    raw["integrity"]["hash_algorithm"] = algorithm.value
    raw["integrity"]["previous_audit_hash"] = previous_audit_hash
    raw["integrity"]["record_hash"] = "0" * 64

    sealed_hash = compute_audit_hash(raw, algorithm=algorithm)
    sealed_integrity = IntegrityProof(
        hash_algorithm=algorithm,
        record_hash=sealed_hash,
        previous_audit_hash=previous_audit_hash,
        retention_until=log.integrity.retention_until,
    )
    return log.model_copy(update={"integrity": sealed_integrity})


@dataclass(frozen=True)
class ChainVerificationResult:
    is_valid: bool
    checked_count: int
    errors: list[str]


def verify_persisted_chain(records: list[dict[str, Any]]) -> ChainVerificationResult:
    """Verify sequential ordering, previous_audit_hash linkage, and per-record digest."""
    errors: list[str] = []
    expected_prev: str | None = None

    for idx, rec in enumerate(records):
        integrity = rec["integrity"]
        algo = HashAlgorithm(integrity["hash_algorithm"])
        prev_hash = integrity["previous_audit_hash"]
        recorded_hash = integrity["record_hash"]

        if prev_hash != expected_prev:
            errors.append(
                f"pos={idx} audit_id={rec['audit_id']}: previous_audit_hash={prev_hash!r} "
                f"expected={expected_prev!r}"
            )

        recomputed = compute_audit_hash(rec, algorithm=algo)
        if recorded_hash != recomputed:
            errors.append(
                f"pos={idx} audit_id={rec['audit_id']}: record_hash={recorded_hash} "
                f"recomputed={recomputed}"
            )

        expected_prev = recorded_hash

    return ChainVerificationResult(
        is_valid=len(errors) == 0,
        checked_count=len(records),
        errors=errors,
    )
