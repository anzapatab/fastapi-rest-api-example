"""
Async integration tests for the Energy Asset Management API.

Each test function gets a fresh in-memory SQLite database via the
``client`` fixture, which overrides the ``get_db`` dependency. No cleanup
or teardown is required between tests.
"""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.database import get_db
from src.main import app
from src.models import Base

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="function")
async def client():
    """
    Yield an AsyncClient backed by a fresh in-memory SQLite database.

    The ``get_db`` dependency is overridden so every test is fully isolated.
    """
    test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    TestSession = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with TestSession() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()
    await test_engine.dispose()


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data


# ---------------------------------------------------------------------------
# Generator CRUD
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_generator(client: AsyncClient):
    payload = {
        "name": "Atacama Solar PV 1",
        "technology": "solar",
        "capacity_mw": 150.0,
        "min_output_mw": 0.0,
        "ramp_rate_mw_min": 5.0,
        "location": "Atacama Desert, Chile",
        "commissioned_date": "2022-06-15",
    }
    response = await client.post("/api/v1/generators", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["id"] == 1
    assert data["name"] == "Atacama Solar PV 1"
    assert data["technology"] == "solar"
    assert data["capacity_mw"] == 150.0
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_create_generator_duplicate_name_returns_409(client: AsyncClient):
    payload = {
        "name": "Wind Farm Norte",
        "technology": "wind",
        "capacity_mw": 80.0,
    }
    await client.post("/api/v1/generators", json=payload)
    response = await client.post("/api/v1/generators", json=payload)
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_list_generators_pagination(client: AsyncClient):
    for i in range(5):
        await client.post(
            "/api/v1/generators",
            json={"name": f"Generator {i}", "technology": "thermal", "capacity_mw": 100.0},
        )

    response = await client.get("/api/v1/generators?limit=3&offset=0")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 5
    assert len(data["items"]) == 3
    assert data["limit"] == 3
    assert data["offset"] == 0

    response2 = await client.get("/api/v1/generators?limit=3&offset=3")
    data2 = response2.json()
    assert len(data2["items"]) == 2


@pytest.mark.asyncio
async def test_filter_generators_by_technology(client: AsyncClient):
    await client.post(
        "/api/v1/generators",
        json={"name": "Solar A", "technology": "solar", "capacity_mw": 50.0},
    )
    await client.post(
        "/api/v1/generators",
        json={"name": "Wind B", "technology": "wind", "capacity_mw": 60.0},
    )
    await client.post(
        "/api/v1/generators",
        json={"name": "Solar C", "technology": "solar", "capacity_mw": 70.0},
    )

    response = await client.get("/api/v1/generators?technology=solar")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert all(item["technology"] == "solar" for item in data["items"])


@pytest.mark.asyncio
async def test_get_generator_not_found(client: AsyncClient):
    response = await client.get("/api/v1/generators/9999")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_partial_update_generator(client: AsyncClient):
    create_resp = await client.post(
        "/api/v1/generators",
        json={"name": "BESS Storage 1", "technology": "bess", "capacity_mw": 30.0},
    )
    gen_id = create_resp.json()["id"]

    patch_resp = await client.patch(
        f"/api/v1/generators/{gen_id}",
        json={"capacity_mw": 40.0, "location": "Antofagasta, Chile"},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["capacity_mw"] == 40.0
    assert updated["location"] == "Antofagasta, Chile"
    assert updated["technology"] == "bess"  # unchanged


@pytest.mark.asyncio
async def test_soft_delete_generator(client: AsyncClient):
    create_resp = await client.post(
        "/api/v1/generators",
        json={"name": "Hydro Plant 1", "technology": "hydro", "capacity_mw": 200.0},
    )
    gen_id = create_resp.json()["id"]

    delete_resp = await client.delete(f"/api/v1/generators/{gen_id}")
    assert delete_resp.status_code == 204

    # Should not appear in default listing (is_active=True filter)
    list_resp = await client.get("/api/v1/generators")
    ids = [item["id"] for item in list_resp.json()["items"]]
    assert gen_id not in ids

    # Still retrievable directly
    get_resp = await client.get(f"/api/v1/generators/{gen_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["is_active"] is False


# ---------------------------------------------------------------------------
# Production records
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def generator_id(client: AsyncClient) -> int:
    resp = await client.post(
        "/api/v1/generators",
        json={"name": "Test Generator", "technology": "solar", "capacity_mw": 100.0},
    )
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_create_production_record(client: AsyncClient, generator_id: int):
    payload = {
        "timestamp": "2024-06-01T12:00:00",
        "output_mw": 75.0,
        "capacity_factor": 0.75,
    }
    response = await client.post(
        f"/api/v1/generators/{generator_id}/production", json=payload
    )
    assert response.status_code == 201
    data = response.json()
    assert data["generator_id"] == generator_id
    assert data["output_mw"] == 75.0
    assert data["capacity_factor"] == 0.75


@pytest.mark.asyncio
async def test_create_production_record_exceeds_capacity(
    client: AsyncClient, generator_id: int
):
    payload = {
        "timestamp": "2024-06-01T13:00:00",
        "output_mw": 999.0,  # exceeds 100 MW capacity
        "capacity_factor": 9.99,
    }
    response = await client.post(
        f"/api/v1/generators/{generator_id}/production", json=payload
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_production_record_for_missing_generator(client: AsyncClient):
    payload = {"timestamp": "2024-06-01T12:00:00", "output_mw": 10.0}
    response = await client.post("/api/v1/generators/9999/production", json=payload)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_production_summary(client: AsyncClient, generator_id: int):
    records = [
        {"timestamp": "2024-06-01T10:00:00", "output_mw": 60.0, "capacity_factor": 0.6},
        {"timestamp": "2024-06-01T11:00:00", "output_mw": 80.0, "capacity_factor": 0.8},
        {"timestamp": "2024-06-01T12:00:00", "output_mw": 100.0, "capacity_factor": 1.0},
    ]
    for r in records:
        await client.post(f"/api/v1/generators/{generator_id}/production", json=r)

    response = await client.get(
        f"/api/v1/generators/{generator_id}/production/summary"
    )
    assert response.status_code == 200
    data = response.json()
    assert data["record_count"] == 3
    assert abs(data["avg_output_mw"] - 80.0) < 0.01
    assert abs(data["avg_capacity_factor"] - 0.8) < 0.01
    assert abs(data["total_energy_mwh"] - 240.0) < 0.01
