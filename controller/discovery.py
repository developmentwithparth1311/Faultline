"""Topology discovery from Docker Compose."""

import re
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


def _parse_depends_on(raw_depends: Any) -> list[str]:
    if not raw_depends:
        return []
    if isinstance(raw_depends, list):
        return [str(item).strip() for item in raw_depends if str(item).strip()]
    if isinstance(raw_depends, dict):
        return [str(k).strip() for k in raw_depends.keys() if str(k).strip()]
    return []


def _infer_env_targets(raw_env: Any, service_names: set[str], self_name: str) -> list[str]:
    """Infer downstream service calls from environment variables referencing service hostnames."""
    if not raw_env:
        return []
    values: list[str] = []
    if isinstance(raw_env, dict):
        values = [str(v) for v in raw_env.values() if v is not None]
    elif isinstance(raw_env, list):
        for item in raw_env:
            text = str(item)
            values.append(text.split("=", 1)[1] if "=" in text else text)

    found: list[str] = []
    combined = " ".join(values)
    for candidate in sorted(service_names):
        if candidate == self_name:
            continue
        # Match service name in URLs or host references (e.g. http://payments:8000, redis://redis:6379, host=db)
        pattern = rf"(?:://|@|[=,\s]|^){re.escape(candidate)}(?:[:/\s,]|$)"
        if re.search(pattern, combined):
            found.append(candidate)
    return found


def parse_compose_yaml(
    yaml_content: str,
    *,
    exclude_infra: bool = False,
    default_project: str = "custom-app",
) -> Topology:
    """Parse raw Docker Compose YAML text into service nodes and inferred call edges."""
    try:
        data = yaml.safe_load(yaml_content)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML syntax: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("services"), dict) or not data["services"]:
        raise ValueError("Compose YAML must define a non-empty 'services' mapping")

    project = str(data.get("name") or default_project)
    raw_services: dict[str, Any] = data["services"]

    service_names = {
        str(name)
        for name in raw_services
        if not (exclude_infra and str(name) in INFRA_SERVICES)
    }

    nodes: list[ServiceNode] = []
    edges: list[TopologyEdge] = []
    seen_edges: set[tuple[str, str]] = set()

    for raw_name, cfg in raw_services.items():
        name = str(raw_name)
        if exclude_infra and name in INFRA_SERVICES:
            continue
        cfg = cfg or {}
        labels = _parse_labels(cfg.get("labels"))
        chaos_enabled = labels.get("chaos.enabled", "").lower() == "true"

        raw_calls = labels.get("chaos.calls", "")
        explicit_calls = [t.strip() for t in raw_calls.split(",") if t.strip()]
        depends_calls = _parse_depends_on(cfg.get("depends_on"))
        env_calls = _infer_env_targets(cfg.get("environment"), service_names, name)

        # Preserve order while deduplicating inferred calls
        merged_calls: list[str] = []
        for target in [*explicit_calls, *depends_calls, *env_calls]:
            if target in service_names and target != name and target not in merged_calls:
                merged_calls.append(target)

        nodes.append(
            ServiceNode(
                id=name,
                name=name,
                host_port=_parse_host_port(cfg.get("ports")),
                chaos_enabled=chaos_enabled,
                calls=merged_calls,
            )
        )

        for target in merged_calls:
            key = (name, target)
            if key not in seen_edges:
                seen_edges.add(key)
                edges.append(TopologyEdge(source=name, target=target))

    return Topology(project=project, nodes=nodes, edges=edges)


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
