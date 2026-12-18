# src/agent_validator/postgres_audit_repo.py
import json
from dataclasses import dataclass

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation

from .api.exceptions import AuditChainConflictError, AuditPersistenceError
from .audit_chain import lock_key_for_chain, seal_audit_log
from .schemas.audit_models import ValidationAuditLog


@dataclass(slots=True)
class PostgresAuditRepository:
    conn: AsyncConnection
    chain_key: str = "global"

    async def get_latest_hash(self) -> str | None:
        async with self.conn.cursor() as cur:
            await cur.execute(
                """
                SELECT record_hash
                FROM validation_audit_logs
                WHERE chain_key = %s
                ORDER BY seq_no DESC
                LIMIT 1
                """,
                (self.chain_key,),
            )
            row = await cur.fetchone()
            return str(row[0]) if row else None

    async def append(self, log: ValidationAuditLog) -> ValidationAuditLog:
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

                    sealed_log = seal_audit_log(log, previous_audit_hash=prev_hash)
                    payload_str = json.dumps(sealed_log.model_dump(mode="json"), ensure_ascii=False)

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

# src/agent_validator/postgres_audit_repo.py (addition)
from typing import Any


class AuditChainReader(Protocol):
    async def list_chain_records(
        self,
        *,
        chain_key: str = "global",
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]: ...
    async def list_chain_records(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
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
                records: list[dict[str, Any]] = []
                for (payload_json,) in rows:
                    if isinstance(payload_json, str):
                        records.append(json.loads(payload_json))
                    elif isinstance(payload_json, dict):
                        records.append(payload_json)
                return records
        except Exception as exc:
            raise AuditPersistenceError(
                "Failed to load audit log records from PostgreSQL for chain verification."
            ) from exc
