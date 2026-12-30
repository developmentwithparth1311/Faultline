"""Topology discovery from Docker Compose."""

from pathlib import Path
from typing import Any

import yaml

from controller.models import ServiceNode, Topology, TopologyEdge

DEFAULT_COMPOSE_PATH = Path(__file__).resolve().parent.parent / "shop" / "docker-compose.yml"
INFRA_SERVICES = {"toxiproxy"}


def _parse_labels(raw_labels: Any) -> dict[str, str]:
    """Normalize Compose labels (list of 'k=v' or dict) into a string mapping."""
    if not raw_labels:
        return {}
    if isinstance(raw_labels, dict):
        return {str(k): str(v) for k, v in raw_labels.items()}
    labels: dict[str, str] = {}
    if isinstance(raw_labels, list):
        for item in raw_labels:
            text = str(item)
            if "=" in text:
                key, value = text.split("=", 1)
                labels[key.strip()] = value.strip()
            else:
                labels[text.strip()] = ""
    return labels


def _parse_host_port(raw_ports: Any) -> int | None:
    """Extract the first published host port from Compose port mappings."""
    if not raw_ports or not isinstance(raw_ports, list):
        return None
    first = raw_ports[0]
    if isinstance(first, dict):
        published = first.get("published")
        return int(published) if published is not None else None
    if isinstance(first, str):
        # Handles "8100:8000" and "127.0.0.1:8100:8000"
        parts = first.split(":")
        if len(parts) >= 2:
            host_part = parts[-2]
            if host_part.isdigit():
                return int(host_part)
    return None


def discover_topology(compose_path: Path | str | None = None) -> Topology:
    """Parse a Docker Compose file into service nodes and call edges."""
    path = Path(compose_path) if compose_path is not None else DEFAULT_COMPOSE_PATH
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    project = str(data.get("name") or path.parent.name)
    raw_services: dict[str, Any] = data.get("services") or {}

    service_names = {name for name in raw_services if name not in INFRA_SERVICES}
    nodes: list[ServiceNode] = []
    edges: list[TopologyEdge] = []

    for name, cfg in raw_services.items():
        if name in INFRA_SERVICES:
            continue
        cfg = cfg or {}
        labels = _parse_labels(cfg.get("labels"))
        chaos_enabled = labels.get("chaos.enabled", "").lower() == "true"

        raw_calls = labels.get("chaos.calls", "")
        calls = [target.strip() for target in raw_calls.split(",") if target.strip()]

        nodes.append(
            ServiceNode(
                id=name,
                name=name,
                host_port=_parse_host_port(cfg.get("ports")),
                chaos_enabled=chaos_enabled,
                calls=calls,
            )
        )

        for target in calls:
            if target in service_names:
                edges.append(TopologyEdge(source=name, target=target))

    return Topology(project=project, nodes=nodes, edges=edges)
