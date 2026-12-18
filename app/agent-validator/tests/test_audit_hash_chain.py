# tests/test_audit_hash_chain.py
from copy import deepcopy
from typing import Any

import pytest
from httpx import AsyncClient

from agent_validator.audit import compute_audit_hash
from agent_validator.schemas.enums import HashAlgorithm
from tests.conftest import FakeEvaluator, InMemoryAuditRepository

ENDPOINT = "/api/v1/validations"


def _build_payload(request_id: str, th_days: int = 15, sg_days: int = 14) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "submitted_at": "2026-12-19T04:47:00+07:00",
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
                "content": f"ระยะเวลาพิจารณากรมธรรม์คือ {th_days} วัน",
            },
            {
                "candidate_id": "cand_sg",
                "agent_id": "agent-sg-01",
                "region": "sg-SG",
                "jurisdiction": "SG",
                "language": "en",
                "content": f"The free-look period is {sg_days} calendar days.",
            },
        ],
    }


def _verify_chain(records: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Verify per-record SHA-256 hash and previous_audit_hash linkage across a chain."""
    errors: list[str] = []
    expected_prev_hash: str | None = None

    for idx, rec in enumerate(records):
        integrity = rec["integrity"]
        algo = HashAlgorithm(integrity["hash_algorithm"])
        recorded_hash = integrity["record_hash"]
        prev_hash = integrity["previous_audit_hash"]

        if prev_hash != expected_prev_hash:
            errors.append(
                f"index={idx} ({rec['audit_id']}): previous_audit_hash mismatch "
                f"(got={prev_hash}, expected={expected_prev_hash})"
            )

        recomputed_hash = compute_audit_hash(rec, algorithm=algo)
        if recorded_hash != recomputed_hash:
            errors.append(
                f"index={idx} ({rec['audit_id']}): record_hash mismatch "
                f"(got={recorded_hash}, recomputed={recomputed_hash})"
            )

        expected_prev_hash = recorded_hash

    return len(errors) == 0, errors


@pytest.mark.asyncio
async def test_audit_hash_chain_links_multiple_records(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context

    responses = []
    for i in range(3):
        res = await client.post(
            ENDPOINT,
            json=_build_payload(request_id=f"req_chain_{i:03d}"),
        )
        assert res.status_code == 200
        responses.append(res.json())

    assert len(repo.records) == 3
    assert responses[0]["integrity"]["previous_audit_hash"] is None
    assert (
        responses[1]["integrity"]["previous_audit_hash"]
        == responses[0]["integrity"]["record_hash"]
    )
    assert (
        responses[2]["integrity"]["previous_audit_hash"]
        == responses[1]["integrity"]["record_hash"]
    )

    is_valid, errors = _verify_chain(responses)
    assert is_valid is True, f"Unexpected chain errors: {errors}"


@pytest.mark.asyncio
async def test_tampering_middle_record_breaks_hash_and_chain(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context

    for i in range(3):
        res = await client.post(
            ENDPOINT,
            json=_build_payload(request_id=f"req_tamper_{i:03d}"),
        )
        assert res.status_code == 200

    chain_dicts = [rec.model_dump(mode="json") for rec in repo.records]
    tampered = deepcopy(chain_dicts)

    # Simulate retroactive modification of record #1 (e.g., altering confidence_score)
    tampered[1]["confidence_score"] = 0.99

    is_valid, errors = _verify_chain(tampered)
    assert is_valid is False
    assert any("req_tamper_001" in err and "record_hash mismatch" in err for err in errors)


@pytest.mark.asyncio
async def test_reordering_records_is_detected_by_chain_verification(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context

    for i in range(3):
        res = await client.post(
            ENDPOINT,
            json=_build_payload(request_id=f"req_order_{i:03d}"),
        )
        assert res.status_code == 200

    chain_dicts = [rec.model_dump(mode="json") for rec in repo.records]
    # Swap record #1 and #2 while leaving their individual hashes intact
    reordered = [chain_dicts[0], chain_dicts[2], chain_dicts[1]]

    is_valid, errors = _verify_chain(reordered)
    assert is_valid is False
    assert any("previous_audit_hash mismatch" in err for err in errors)
