# src/agent_validator/postgres_audit_repo.py
import json
from dataclasses import dataclass
from typing import Any, Protocol

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation

from .api.exceptions import AuditChainConflictError, AuditPersistenceError
from .audit_chain import lock_key_for_chain, seal_audit_log
from .schemas.audit_models import ValidationAuditLog
from .schemas.enums import HashAlgorithm


class AuditChainReader(Protocol):
    async def list_chain_records(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]: ...

    async def get_previous_hash_before_seq(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
    ) -> str | None: ...


def _parse_payload_json(raw_payload: Any) -> dict[str, Any]:
    if isinstance(raw_payload, dict):
        return raw_payload
    if isinstance(raw_payload, str):
        parsed = json.loads(raw_payload)
        if isinstance(parsed, dict):
            return parsed
    msg = "Stored payload_json must decode to a JSON object"
    raise ValueError(msg)


@dataclass(slots=True)
class PostgresAuditRepository:
    conn: AsyncConnection
    chain_key: str = "global"
    hash_algorithm: HashAlgorithm = HashAlgorithm.SHA_256

    async def append(self, log: ValidationAuditLog) -> ValidationAuditLog:
        """Seal log with latest chain hash under a transaction advisory lock and insert."""
        lock_id = lock_key_for_chain(self.chain_key)
        try:
            async with self.conn.transaction():
                async with self.conn.cursor() as cur:
                    await cur.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))

                    await cur.execute(
                        """
                        SELECT seq_no, record_hash
                        FROM validation_audit_logs
                        WHERE chain_key = %s
                        ORDER BY seq_no DESC
                        LIMIT 1
                        """,
                        (self.chain_key,),
                    )
                    last_row = await cur.fetchone()
                    next_seq = (int(last_row[0]) + 1) if last_row else 1
                    prev_hash = str(last_row[1]) if last_row else None

                    sealed_log = seal_audit_log(
                        log,
                        previous_audit_hash=prev_hash,
                        algorithm=self.hash_algorithm,
                    )
                    payload_str = json.dumps(
                        sealed_log.model_dump(mode="json"),
                        ensure_ascii=False,
                    )

                    await cur.execute(
                        """
                        INSERT INTO validation_audit_logs (
                            audit_id,
                            request_id,
                            chain_key,
                            seq_no,
                            recorded_at,
                            validator_version,
                            decision,
                            confidence_score,
                            hash_algorithm,
                            record_hash,
                            previous_audit_hash,
                            payload_json
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                        """,
                        (
                            sealed_log.audit_id,
                            sealed_log.request_id,
                            self.chain_key,
                            next_seq,
                            sealed_log.recorded_at,
                            sealed_log.validator_version,
                            sealed_log.decision.value,
                            sealed_log.confidence_score,
                            sealed_log.integrity.hash_algorithm.value,
                            sealed_log.integrity.record_hash,
                            sealed_log.integrity.previous_audit_hash,
                            payload_str,
                        ),
                    )
                    return sealed_log
        except UniqueViolation as exc:
            raise AuditChainConflictError(
                f"Audit chain conflict on chain_key={self.chain_key!r}"
            ) from exc
        except AuditChainConflictError:
            raise
        except Exception as exc:
            raise AuditPersistenceError(
                "Failed to append immutable audit record to PostgreSQL."
            ) from exc

    async def list_chain_records(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Fetch persisted audit payload JSON objects in ascending sequence order."""
        effective_chain = chain_key or self.chain_key
        try:
            async with self.conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT payload_json
                    FROM validation_audit_logs
                    WHERE chain_key = %s
                      AND seq_no >= %s
                    ORDER BY seq_no ASC
                    LIMIT %s
                    """,
                    (effective_chain, from_seq, limit),
                )
                rows = await cur.fetchall()
                return [_parse_payload_json(row[0]) for row in rows]
        except Exception as exc:
            raise AuditPersistenceError(
                "Failed to load audit log records from PostgreSQL for chain verification."
            ) from exc

    async def get_previous_hash_before_seq(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
    ) -> str | None:
        """Return record_hash immediately preceding from_seq, or None if from_seq <= 1."""
        if from_seq <= 1:
            return None

        effective_chain = chain_key or self.chain_key
        try:
            async with self.conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT record_hash
                    FROM validation_audit_logs
                    WHERE chain_key = %s
                      AND seq_no < %s
                    ORDER BY seq_no DESC
                    LIMIT 1
                    """,
                    (effective_chain, from_seq),
                )
                row = await cur.fetchone()
                return str(row[0]) if row else None
        except Exception as exc:
            raise AuditPersistenceError(
                "Failed to fetch predecessor audit hash from PostgreSQL."
            ) from exc

# src/agent_validator/postgres_audit_repo.py (AuditChainReader protocol)
class AuditChainReader(Protocol):
    async def list_chain_records(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]: ...

    async def get_previous_hash_before_seq(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
    ) -> str | None: ...
