# tests/conftest.py
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from agent_validator.app import create_app
from agent_validator.engine import CrossRegionValidatorEngine
from agent_validator.schemas.audit_models import DomainCheckResult, ValidationAuditLog
from agent_validator.schemas.enums import CheckStatus, ValidationDomain
from agent_validator.schemas.input_models import ValidationInput
from agent_validator.audit_chain import seal_audit_log
from agent_validator.schemas.audit_models import ValidationAuditLog



@dataclass
class InMemoryAuditRepository:
    records: list[ValidationAuditLog] = field(default_factory=list)

    async def append(self, log: ValidationAuditLog) -> ValidationAuditLog:
        prev_hash = self.records[-1].integrity.record_hash if self.records else None
        sealed = seal_audit_log(log, previous_audit_hash=prev_hash)
        self.records.append(sealed)
        return sealed



@dataclass
class FakeEvaluator:
    mode: str = "pass"

    async def evaluate(
        self, payload: ValidationInput
    ) -> tuple[list[DomainCheckResult], list, list[str]]:
        if self.mode == "timeout":
            raise TimeoutError("simulated evaluator timeout")
        if self.mode == "runtime_error":
            raise RuntimeError("simulated evaluator crash")

        checks = [
            DomainCheckResult(
                domain=ValidationDomain.FACTUAL_CONSISTENCY,
                status=CheckStatus.PASS,
                score=0.95,
                notes="Claims match across regions.",
            ),
            DomainCheckResult(
                domain=ValidationDomain.LOCAL_LAWS_AND_COMPLIANCE,
                status=CheckStatus.PASS,
                score=0.92,
                notes="Compliant with jurisdiction rules.",
            ),
        ]
        return checks, [], ["policy_kb_v1"]


@pytest_asyncio.fixture
async def test_context() -> AsyncIterator[tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator]]:
    repo = InMemoryAuditRepository()
    evaluator = FakeEvaluator()
    engine = CrossRegionValidatorEngine(evaluator=evaluator, audit_repo=repo)
    app = create_app(engine=engine, audit_repository=repo)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, repo, evaluator

# tests/conftest.py (additions to InMemoryAuditRepository)
from typing import Any


@dataclass
class InMemoryAuditRepository:
    records: list[ValidationAuditLog] = field(default_factory=list)
    stored_payloads: list[dict[str, Any]] = field(default_factory=list)

    async def append(self, log: ValidationAuditLog) -> ValidationAuditLog:
        prev_hash = self.records[-1].integrity.record_hash if self.records else None
        sealed = seal_audit_log(log, previous_audit_hash=prev_hash)
        self.records.append(sealed)
        self.stored_payloads.append(sealed.model_dump(mode="json"))
        return sealed

    async def list_chain_records(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        _ = chain_key
        start_idx = max(from_seq - 1, 0)
        return [dict(item) for item in self.stored_payloads[start_idx : start_idx + limit]]

    async def get_previous_hash_before_seq(
        self,
        *,
        chain_key: str | None = None,
        from_seq: int = 1,
    ) -> str | None:
        _ = chain_key
        if from_seq <= 1:
            return None
        prev_idx = from_seq - 2
        if prev_idx < 0 or prev_idx >= len(self.stored_payloads):
            return None
        integrity = self.stored_payloads[prev_idx].get("integrity", {})
        return integrity.get("record_hash")
