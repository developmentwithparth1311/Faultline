"""Pydantic data models for Faultline controller."""

from pydantic import BaseModel, Field


class ServiceNode(BaseModel):
    id: str
    name: str
    host_port: int | None = None
    chaos_enabled: bool = False
    calls: list[str] = Field(default_factory=list)


class TopologyEdge(BaseModel):
    source: str
    target: str


class Topology(BaseModel):
    project: str
    nodes: list[ServiceNode]
    edges: list[TopologyEdge]
