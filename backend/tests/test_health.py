from fastapi.testclient import TestClient


def test_root_endpoint(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "RK-COGNITIVE-GRID"
    assert data["health"] == "/api/v1/health"


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "RK-COGNITIVE-GRID"
    assert data["version"] == "0.1.0"
    assert isinstance(data["uptime_seconds"], (int, float))
    assert data["uptime_seconds"] >= 0
    component_names = {item["name"] for item in data["components"]}
    assert {"api", "postgresql", "neo4j", "redis", "ai_engine"}.issubset(component_names)


def test_unknown_route_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
