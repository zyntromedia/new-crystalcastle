# tests/test_audit_chain_verify_api.py
from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import FakeEvaluator, InMemoryAuditRepository

POST_ENDPOINT = "/api/v1/validations"
VERIFY_ENDPOINT = "/api/v1/validations/audit-chain/verify"


def _payload_for(req_id: str) -> dict[str, Any]:
    return {
        "request_id": req_id,
        "submitted_at": "2026-12-19T05:09:00+07:00",
        "topic": "policy_cooling_off",
        "candidate_outputs": [
            {
                "candidate_id": "cand_th",
                "region": "th-TH",
                "jurisdiction": "TH",
                "language": "th",
                "content": "ระยะเวลาพิจารณากรมธรรม์ 15 วัน",
            },
            {
                "candidate_id": "cand_sg",
                "region": "sg-SG",
                "jurisdiction": "SG",
                "language": "en",
                "content": "Free-look period is 14 days",
            },
        ],
    }


async def _seed_chain(client: AsyncClient, count: int = 4) -> None:
    for i in range(count):
        res = await client.post(POST_ENDPOINT, json=_payload_for(f"req_verify_{i:03d}"))
        assert res.status_code == 200


@pytest.mark.asyncio
async def test_verify_audit_chain_from_seq_one_valid(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, _, _ = test_context
    await _seed_chain(client, count=3)

    res = await client.get(VERIFY_ENDPOINT, params={"chain_key": "global", "from_seq": 1})

    assert res.status_code == 200
    assert res.headers["X-Audit-Chain-Valid"] == "true"
    assert res.headers["X-Audit-Chain-Checked"] == "3"

    body = res.json()
    assert body["chain_key"] == "global"
    assert body["from_seq"] == 1
    assert body["checked_count"] == 3
    assert body["is_valid"] is True
    assert body["errors"] == []


@pytest.mark.asyncio
async def test_verify_audit_chain_slice_from_seq_greater_than_one_valid(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, _, _ = test_context
    await _seed_chain(client, count=4)

    res = await client.get(
        VERIFY_ENDPOINT,
        params={"chain_key": "global", "from_seq": 2, "limit": 2},
    )

    assert res.status_code == 200
    assert res.headers["X-Audit-Chain-Valid"] == "true"
    assert res.headers["X-Audit-Chain-Checked"] == "2"

    body = res.json()
    assert body["from_seq"] == 2
    assert body["checked_count"] == 2
    assert body["is_valid"] is True
    assert body["errors"] == []


@pytest.mark.asyncio
async def test_verify_audit_chain_detects_tampered_record_in_slice(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context
    await _seed_chain(client, count=4)

    # Retroactively modify record at seq_no=3 (index 2) without updating record_hash
    repo.stored_payloads[2]["confidence_score"] = 0.1234

    res = await client.get(
        VERIFY_ENDPOINT,
        params={"chain_key": "global", "from_seq": 2, "limit": 3},
    )

    assert res.status_code == 200
    assert res.headers["X-Audit-Chain-Valid"] == "false"
    assert res.headers["X-Audit-Chain-Checked"] == "3"

    body = res.json()
    assert body["is_valid"] is False
    assert any("record_hash=" in err for err in body["errors"])


@pytest.mark.asyncio
async def test_verify_audit_chain_detects_predecessor_hash_mismatch_on_slice(
    test_context: tuple[AsyncClient, InMemoryAuditRepository, FakeEvaluator],
) -> None:
    client, repo, _ = test_context
    await _seed_chain(client, count=3)

    # Tamper with record #0's record_hash so initial_previous_hash for from_seq=2 no longer matches
    repo.stored_payloads[0]["integrity"]["record_hash"] = "f" * 64

    res = await client.get(
        VERIFY_ENDPOINT,
        params={"chain_key": "global", "from_seq": 2, "limit": 2},
    )

    assert res.status_code == 200
    assert res.headers["X-Audit-Chain-Valid"] == "false"

    body = res.json()
    assert body["is_valid"] is False
    assert any("previous_audit_hash=" in err for err in body["errors"])

