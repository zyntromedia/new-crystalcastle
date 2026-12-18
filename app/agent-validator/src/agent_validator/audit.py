# src/agent_validator/audit.py
import hashlib
import json
from typing import Any, Protocol

from .schemas.audit_models import ValidationAuditLog
from .schemas.enums import HashAlgorithm


def compute_audit_hash(
    audit_payload: dict[str, Any],
    algorithm: HashAlgorithm = HashAlgorithm.SHA_256,
) -> str:
    sanitized = json.loads(json.dumps(audit_payload, default=str))
    integrity = sanitized.get("integrity")
    if isinstance(integrity, dict):
        integrity.pop("record_hash", None)

    canonical_bytes = json.dumps(
        sanitized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    digest = (
        hashlib.sha256(canonical_bytes)
        if algorithm == HashAlgorithm.SHA_256
        else hashlib.sha512(canonical_bytes)
    )
    return digest.hexdigest()


class AuditRepository(Protocol):
    async def get_latest_hash(self) -> str | None: ...
    async def append(self, log: ValidationAuditLog) -> None: ...
