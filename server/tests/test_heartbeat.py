"""Tests for heartbeat endpoint."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rp_server.models import AgentVersion, Host


@pytest.mark.asyncio
async def test_heartbeat_success(
    client: AsyncClient,
    test_db: AsyncSession,
    enrollment_token: str,
) -> None:
    """Test successful heartbeat submission."""
    # Enroll a host first
    enroll_response = await client.post(
        "/v1/enroll",
        json={
            "token": enrollment_token,
            "hostname": "test-host",
            "group": "test-group",
            "host_fingerprint": "abc123",
            "os": "linux",
            "arch": "x86_64",
            "agent_version": "0.1.0",
        },
    )
    assert enroll_response.status_code == 201
    host_id = enroll_response.json()["host_id"]

    # Send heartbeat
    response = await client.post(
        "/v1/heartbeat",
        json={
            "host_id": host_id,
            "cpu_pct": 45.2,
            "mem_pct": 62.8,
            "load_1m": 1.5,
            "uptime_s": 86400,
            "agent_version": "0.1.0",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "server_ts" in data

    # Verify host.last_seen_at was updated
    stmt = select(Host).where(Host.id == uuid.UUID(host_id))
    result = await test_db.execute(stmt)
    host = result.scalar_one()
    assert host.last_seen_at is not None


@pytest.mark.asyncio
async def test_heartbeat_unknown_host(client: AsyncClient) -> None:
    """Test heartbeat for non-existent host."""
    fake_host_id = str(uuid.uuid4())

    response = await client.post(
        "/v1/heartbeat",
        json={
            "host_id": fake_host_id,
            "cpu_pct": 50.0,
            "mem_pct": 60.0,
            "agent_version": "0.1.0",
        },
    )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_heartbeat_validation(client: AsyncClient, enrollment_token: str) -> None:
    """Test heartbeat validation for out-of-range values."""
    enroll_response = await client.post(
        "/v1/enroll",
        json={
            "token": enrollment_token,
            "hostname": "test-host",
            "group": "test-group",
            "host_fingerprint": "abc123",
            "os": "linux",
            "arch": "x86_64",
            "agent_version": "0.1.0",
        },
    )
    host_id = enroll_response.json()["host_id"]

    # Invalid cpu_pct > 100
    response = await client.post(
        "/v1/heartbeat",
        json={
            "host_id": host_id,
            "cpu_pct": 150.0,
            "mem_pct": 60.0,
            "agent_version": "0.1.0",
        },
    )

    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_heartbeat_reconciles_agent_version(
    client: AsyncClient,
    test_db: AsyncSession,
    enrollment_token: str,
) -> None:
    """Heartbeat updates Host.agent_version, fixing drift from enroll time.

    Regression for v1.0.2: hosts enrolled with a wrong/stale agent_version
    (e.g. the install.sh ``main`` literal bug) should converge once they
    start sending heartbeats with the resolved semver.
    """
    enroll_response = await client.post(
        "/v1/enroll",
        json={
            "token": enrollment_token,
            "hostname": "test-host",
            "group": "test-group",
            "host_fingerprint": "abc123",
            "os": "linux",
            "arch": "x86_64",
            "agent_version": "main",
        },
    )
    assert enroll_response.status_code == 201
    host_id = enroll_response.json()["host_id"]

    # Confirm initial DB state reflects the (buggy) enroll value
    stmt = select(Host).where(Host.id == uuid.UUID(host_id))
    host = (await test_db.execute(stmt)).scalar_one()
    await test_db.refresh(host)
    assert host.agent_version == "main"

    # Heartbeat with corrected semver
    response = await client.post(
        "/v1/heartbeat",
        json={
            "host_id": host_id,
            "cpu_pct": 10.0,
            "mem_pct": 20.0,
            "agent_version": "1.0.2",
        },
    )
    assert response.status_code == 200

    # Host row should now reflect the heartbeat's version
    host = (await test_db.execute(stmt)).scalar_one()
    await test_db.refresh(host)
    assert host.agent_version == "1.0.2"


async def _enroll(client: AsyncClient, token: str) -> str:
    response = await client.post(
        "/v1/enroll",
        json={
            "token": token,
            "hostname": "test-host",
            "group": "test-group",
            "host_fingerprint": "abc123",
            "os": "linux",
            "arch": "x86_64",
            "agent_version": "0.1.0",
        },
    )
    assert response.status_code == 201
    return response.json()["host_id"]


async def _agent_version(db: AsyncSession, host_id: str) -> str | None:
    db.expire_all()
    row = await db.get(AgentVersion, uuid.UUID(host_id))
    return row.agent_version if row else None


@pytest.mark.asyncio
@pytest.mark.filterwarnings("error::RuntimeWarning")
async def test_agent_versions_are_persisted(
    client: AsyncClient,
    test_db: AsyncSession,
    enrollment_token: str,
) -> None:
    """heartbeat, version-handshake and rollback all upsert agent_versions.

    Regression for homelab-infra#906: ``db.merge`` was not awaited, so the row
    was never written and every worker logged "coroutine ... never awaited".
    """
    host_id = await _enroll(client, enrollment_token)

    response = await client.post(
        "/v1/heartbeat",
        json={"host_id": host_id, "cpu_pct": 1.0, "mem_pct": 2.0, "agent_version": "1.0.2"},
    )
    assert response.status_code == 200
    assert await _agent_version(test_db, host_id) == "1.0.2"

    response = await client.post(
        "/v1/agent/version-handshake",
        json={
            "host_id": host_id,
            "agent_version": "1.1.0",
            "api_compat_min": "0.1.0",
            "api_compat_max": "1.0.0",
        },
    )
    assert response.status_code == 200
    assert await _agent_version(test_db, host_id) == "1.1.0"

    response = await client.post(
        "/v1/agent/rollback",
        json={"host_id": host_id, "from_version": "1.1.0", "to_version": "1.0.2", "reason": "test"},
    )
    assert response.status_code == 200
    assert await _agent_version(test_db, host_id) == "1.0.2"


@pytest.mark.asyncio
async def test_version_handshake_rejects_bad_host_id(client: AsyncClient) -> None:
    response = await client.post(
        "/v1/agent/version-handshake",
        json={
            "host_id": "nope",
            "agent_version": "1",
            "api_compat_min": "0",
            "api_compat_max": "1",
        },
    )
    assert response.status_code == 400
