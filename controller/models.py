"""Pydantic data models for Faultline controller."""

from typing import Literal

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


AttackType = Literal["kill", "pause", "latency"]


class AttackRequest(BaseModel):
    type: AttackType
    target: str
    duration_s: int = Field(default=15, ge=1, le=30)
