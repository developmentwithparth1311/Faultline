"""Tests for Docker Compose topology discovery and GET /api/topology."""

from fastapi.testclient import TestClient

from controller.discovery import discover_topology
from controller.main import app

client = TestClient(app)

EXPECTED_EDGES = {
    ("gateway", "orders"),
    ("orders", "inventory"),
    ("orders", "payments"),
    ("inventory", "redis"),
}


def test_discover_topology_edges_and_nodes() -> None:
    topology = discover_topology()

    assert topology.project == "shop"

    node_map = {node.id: node for node in topology.nodes}
    assert set(node_map.keys()) == {"gateway", "orders", "inventory", "payments", "redis"}

    assert node_map["inventory"].chaos_enabled is True
    assert node_map["payments"].chaos_enabled is True
    assert node_map["gateway"].chaos_enabled is False
    assert node_map["orders"].chaos_enabled is False
    assert node_map["redis"].chaos_enabled is False

    assert node_map["gateway"].host_port == 8100
    assert node_map["orders"].host_port == 8101
    assert node_map["inventory"].host_port == 8102
    assert node_map["payments"].host_port == 8103
    assert node_map["redis"].host_port is None

    actual_edges = {(edge.source, edge.target) for edge in topology.edges}
    assert actual_edges == EXPECTED_EDGES


def test_api_topology_endpoint() -> None:
    response = client.get("/api/topology")
    assert response.status_code == 200

    payload = response.json()
    assert payload["project"] == "shop"

    actual_edges = {(edge["source"], edge["target"]) for edge in payload["edges"]}
    assert actual_edges == EXPECTED_EDGES
