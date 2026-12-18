# src/agent_validator/audit_chain.py
import hashlib
from dataclasses import dataclass, field
from typing import Any

from .audit import compute_audit_hash
from .schemas.audit_models import IntegrityProof, ValidationAuditLog
from .schemas.enums import HashAlgorithm


def lock_key_for_chain(chain_key: str) -> int:
    """Derive a deterministic signed 64-bit integer for PostgreSQL pg_advisory_xact_lock."""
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
    errors: list[str] = field(default_factory=list)


def verify_persisted_chain(
    records: list[dict[str, Any]],
    *,
    initial_previous_hash: str | None = None,
) -> ChainVerificationResult:
    """Verify per-record digest and previous_audit_hash linkage across persisted audit records.

    Args:
        records: Audit log dicts ordered by ascending sequence number.
        initial_previous_hash: Expected previous_audit_hash for records[0]. Use None when
            verifying from the start of a chain, or pass the predecessor record's record_hash
            when verifying a sliced window starting at seq_no greater than 1.
    """
    errors: list[str] = []
    expected_prev: str | None = initial_previous_hash

    for idx, rec in enumerate(records):
        audit_id = str(rec.get("audit_id", f"<missing_id_{idx}>"))
        integrity = rec.get("integrity")
        if not isinstance(integrity, dict):
            errors.append(f"pos={idx} audit_id={audit_id}: missing integrity object")
            continue

        algo_raw = integrity.get("hash_algorithm", HashAlgorithm.SHA_256.value)
        try:
            algo = HashAlgorithm(algo_raw)
        except ValueError:
            errors.append(
                f"pos={idx} audit_id={audit_id}: unsupported hash_algorithm={algo_raw!r}"
            )
            continue

        prev_hash = integrity.get("previous_audit_hash")
        recorded_hash = integrity.get("record_hash")

        if prev_hash != expected_prev:
            errors.append(
                f"pos={idx} audit_id={audit_id}: previous_audit_hash={prev_hash!r} "
                f"expected={expected_prev!r}"
            )

        recomputed = compute_audit_hash(rec, algorithm=algo)
        if recorded_hash != recomputed:
            errors.append(
                f"pos={idx} audit_id={audit_id}: record_hash={recorded_hash!r} "
                f"recomputed={recomputed}"
            )

        expected_prev = recorded_hash if isinstance(recorded_hash, str) else None

    return ChainVerificationResult(
        is_valid=len(errors) == 0,
        checked_count=len(records),
        errors=errors,
    )
