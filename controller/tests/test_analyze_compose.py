"""Tests for Bring-Your-Own-Compose advisory parser and POST /api/analyze-compose."""

from fastapi.testclient import TestClient

from controller.discovery import parse_compose_yaml
from controller.main import app

FINTECH_COMPOSE = """
name: fintech-pay
services:
  api-gateway:
    image: nginx:alpine
    ports:
      - "8080:80"
    depends_on:
      - checkout
      - auth
  auth:
    image: example/auth:latest
    environment:
      - REDIS_URL=redis://redis:6379
    depends_on:
      - redis
  checkout:
    image: example/checkout:latest
    environment:
      - LEDGER_URL=http://ledger:8000
      - PAYMENTS_URL=http://payments-provider:8000
    depends_on:
      - ledger
      - payments-provider
  ledger:
    image: example/ledger:latest
    depends_on:
      - postgres
  payments-provider:
    image: example/payments:latest
  postgres:
    image: postgres:16-alpine
  redis:
    image: redis:7-alpine
"""


def test_parse_compose_yaml_infers_depends_on_and_env_edges() -> None:
    topo = parse_compose_yaml(FINTECH_COMPOSE)
    assert topo.project == "fintech-pay"
    node_ids = {n.id for n in topo.nodes}
    assert node_ids == {
        "api-gateway",
        "auth",
        "checkout",
        "ledger",
        "payments-provider",
        "postgres",
        "redis",
    }
    edges = {(e.source, e.target) for e in topo.edges}
    assert ("api-gateway", "checkout") in edges
    assert ("api-gateway", "auth") in edges
    assert ("auth", "redis") in edges
    assert ("checkout", "ledger") in edges
    assert ("checkout", "payments-provider") in edges
    assert ("ledger", "postgres") in edges


def test_analyze_compose_endpoint_returns_graph_and_three_risks() -> None:
    client = TestClient(app)
    resp = client.post("/api/analyze-compose", json={"yaml_content": FINTECH_COMPOSE})
    assert resp.status_code == 200
    data = resp.json()
    assert data["project"] == "fintech-pay"
    assert len(data["nodes"]) == 7
    assert len(data["edges"]) >= 6
    assert len(data["risks"]) == 3
    assert data["source"] in {"llm", "fallback"}
    for risk in data["risks"]:
        assert risk["severity"] in {"high", "medium", "low"}
        assert risk["service"] in {n["id"] for n in data["nodes"]}
        assert risk["recommendation"]


def test_analyze_compose_rejects_invalid_yaml() -> None:
    client = TestClient(app)
    resp = client.post("/api/analyze-compose", json={"yaml_content": "not: [valid: yaml"})
    assert resp.status_code == 400

    empty_resp = client.post("/api/analyze-compose", json={"yaml_content": "version: '3'\n"})
    assert empty_resp.status_code == 400
