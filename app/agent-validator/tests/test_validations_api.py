# tests/test_validations_api.py
from typing import Any

import pytest
from httpx import AsyncClient

from agent_validator.audit import compute_audit_hash
from agent_validator.schemas.enums import HashAlgorithm
from tests.conftest import FakeEvaluator, InMemoryAuditRepository

ENDPOINT = "/api/v1/validations"


def _valid_payload() -> dict[str, Any]:
    return {
        "request_id": "req_20261219_001",
        "submitted_at": "2026-12-19T04:45:00+07:00",
        "topic": "policy_cooling_off",
        "user_context": {
            "target_region": "th-TH",
            "channel": "api",
            "risk_tier": "medium",
        },
        "candidate_outputs": [
            {
                "candidate_id": "cand_th",
                "agent_id": "agent-th-01",
                "region": "th-TH",
                "jurisdiction": "TH",
                "language": "th",
                "content": "ระยะเวลาพิจารณากรมธรรม์ (Free Look Period) คือ 15 วันนับแต่วันที่ได้รับกรมธรรม์",
            },
            {
                "candidate_id": "cand_sg",
                "agent_id": "agent-sg-01",
                "region": "sg-SG",
                "jurisdiction": "SG",
                "language": "en",
                "content": "The free-look period is 14 calendar days from receipt of the policy document.",
            },
        ],
        "authoritative_sources": [
            {
                "source_id": "policy_kb_v1",
                "source_type": "policy_kb",
                "version": "1.0.0",
            }
        ],
    }


@pytest.mark.asyncio
async def test_create_validation_success_and_hash_integrity(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context
    payload = _valid_payload()

    response = await client.post(
        ENDPOINT,
        json=payload,
        headers={"X-Correlation-ID": "corr_trace_999"},
    )

    assert response.status_code == 200
    body = response.json()

    assert body["request_id"] == "req_20261219_001"
    assert body["regions_compared"] == ["th-TH", "sg-SG"]
    assert body["decision"] in {"APPROVED", "APPROVED_WITH_LOCALIZATION"}
    assert 0.0 <= body["confidence_score"] <= 1.0
    assert body["integrity"]["hash_algorithm"] == "SHA-256"

    # Response headers match audit log
    assert response.headers["X-Audit-Id"] == body["audit_id"]
    assert response.headers["X-Validation-Decision"] == body["decision"]
    assert "X-Confidence-Score" in response.headers

    # Recompute SHA-256 hash to verify tamper-evident integrity
    recomputed = compute_audit_hash(body, algorithm=HashAlgorithm.SHA_256)
    assert body["integrity"]["record_hash"] == recomputed

    # Audit log is appended to repository
    assert len(repo.records) == 1
    assert repo.records[0].audit_id == body["audit_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutator",
    [
        # Fewer than 2 distinct regions
        lambda p: p["candidate_outputs"].__setitem__(
            1, {**p["candidate_outputs"][1], "region": "th-TH"}
        ),
        # Invalid locale pattern
        lambda p: p["candidate_outputs"][0].__setitem__("region", "th_TH"),
        # Missing required topic
        lambda p: p.pop("topic"),
        # Confidence out of range
        lambda p: p.setdefault("validation_policy", {}).__setitem__(
            "min_confidence_auto_pass", 1.5
        ),
    ],
)
async def test_create_validation_422_on_invalid_schema(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
    mutator: Any,
) -> None:
    client, repo, _ = test_context
    payload = _valid_payload()
    mutator(payload)

    response = await client.post(ENDPOINT, json=payload)

    assert response.status_code == 422
    assert len(repo.records) == 0


@pytest.mark.asyncio
async def test_create_validation_502_on_evaluator_failure(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, evaluator = test_context
    evaluator.mode = "timeout"

    response = await client.post(ENDPOINT, json=_valid_payload())

    assert response.status_code == 502
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["status"] == 502
    assert problem["code"] == "UPSTREAM_EVALUATOR_ERROR"
    assert problem["instance"] == ENDPOINT
    assert len(repo.records) == 0


@pytest.mark.asyncio
async def test_create_validation_503_on_audit_persistence_failure(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, _ = test_context

    async def _fail_append(_log: object) -> None:
        raise OSError("disk or database write failed")

    monkeypatch.setattr(repo, "append", _fail_append)

    response = await client.post(ENDPOINT, json=_valid_payload())

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["status"] == 503
    assert problem["code"] == "AUDIT_PERSISTENCE_ERROR"
    assert problem["instance"] == ENDPOINT
