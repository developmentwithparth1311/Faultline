import { useEffect, useMemo } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import type {
  AttackType,
  ResilienceStateMap,
  ServiceLiveStatus,
  ServiceState,
  Topology,
} from "../types";
import { TrafficEdge, type TrafficEdgeData } from "./TrafficEdge";

interface ServiceNodeData extends Record<string, unknown> {
  label: string;
  hostPort: number | null;
  chaosEnabled: boolean;
  state: ServiceState | "datastore";
  latencyMs: number | null;
  isAttackTarget: boolean;
  isSelected: boolean;
}

const NODE_POSITIONS: Record<string, { x: number; y: number }> = {
  gateway: { x: 40, y: 155 },
  orders: { x: 290, y: 155 },
  inventory: { x: 560, y: 65 },
  payments: { x: 560, y: 245 },
  redis: { x: 820, y: 65 },
};

const STATE_STYLES: Record<
  ServiceState | "datastore",
  {
    accentBar: string;
    dot: string;
    statusText: string;
    cardBorder: string;
    label: string;
  }
> = {
  healthy: {
    accentBar: "bg-emerald-500",
    dot: "bg-emerald-500",
    statusText: "text-emerald-400",
    cardBorder: "border-zinc-800",
    label: "Healthy",
  },
  degraded: {
    accentBar: "bg-amber-500",
    dot: "bg-amber-500",
    statusText: "text-amber-400",
    cardBorder: "border-amber-500/50",
    label: "Degraded",
  },
  down: {
    accentBar: "bg-red-500",
    dot: "bg-red-500",
    statusText: "text-red-400",
    cardBorder: "border-red-500/60",
    label: "Down",
  },
  datastore: {
    accentBar: "bg-zinc-600",
    dot: "bg-zinc-400",
    statusText: "text-zinc-400",
    cardBorder: "border-zinc-800",
    label: "Datastore",
  },
};

function ServiceCardNode({ data }: NodeProps<Node<ServiceNodeData>>) {
  const style = STATE_STYLES[data.state];

  return (
    <div
      className={`relative min-w-[196px] cursor-pointer overflow-hidden rounded-lg border bg-[#111113] transition-colors duration-200 hover:border-zinc-600 ${
        data.isAttackTarget || data.isSelected
          ? "border-blue-500 ring-1 ring-blue-500/40"
          : style.cardBorder
      }`}
    >
      {/* Top 2px semantic status indicator bar */}
      <div className={`h-[2px] w-full ${style.accentBar}`} />

      <Handle
        type="target"
        position={Position.Left}
        className="!h-2 !w-2 !border !border-zinc-700 !bg-zinc-500"
      />

      <div className="px-3.5 py-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className={`h-2 w-2 shrink-0 rounded-full ${style.dot}`} />
            <span className="font-mono text-[13px] font-semibold tracking-tight text-zinc-100">
              {data.label}
            </span>
          </div>
          {data.hostPort !== null && (
            <span className="font-mono text-[11px] tabular-nums text-zinc-500">
              :{data.hostPort}
            </span>
          )}
        </div>

        <div className="mt-2.5 flex items-center justify-between border-t border-zinc-800/80 pt-2">
          <span className={`text-[11px] font-medium ${style.statusText}`}>
            {style.label}
          </span>
          {data.latencyMs !== null ? (
            <span className="font-mono text-[11px] tabular-nums text-zinc-400">
              {data.latencyMs} ms
            </span>
          ) : (
            <span className="font-mono text-[11px] text-zinc-600">6379</span>
          )}
        </div>

        {data.chaosEnabled && (
          <div className="mt-2 flex items-center justify-between">
            <span
              className={`inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium tracking-wide ${
                data.isAttackTarget
                  ? "bg-blue-500/15 text-blue-300"
                  : "bg-zinc-800/90 text-zinc-400"
              }`}
            >
              {data.isAttackTarget ? "Active Target" : "Chaos Enabled"}
            </span>
          </div>
        )}
      </div>

      <Handle
        type="source"
        position={Position.Right}
        className="!h-2 !w-2 !border !border-zinc-700 !bg-zinc-500"
      />
    </div>
  );
}

const nodeTypes = { service: ServiceCardNode };
const edgeTypes = { traffic: TrafficEdge };

interface ServiceMapProps {
  topology: Topology | null;
  statuses: Record<string, ServiceLiveStatus>;
  activeTarget: string | null;
  activeAttackType?: AttackType | null;
  resilienceState?: ResilienceStateMap;
  trafficActive?: boolean;
  isReplayMode?: boolean;
  selectedService?: string | null;
  onSelectService?: (serviceId: string) => void;
}

export function ServiceMap({
  topology,
  statuses,
  activeTarget,
  activeAttackType = null,
  resilienceState = {},
  trafficActive = false,
  isReplayMode = false,
  selectedService = null,
  onSelectService,
}: ServiceMapProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<ServiceNodeData>>(
    []
  );

  // Initialize nodes when topology loads or changes
  useEffect(() => {
    if (!topology) return;
    setNodes((prev) => {
      const prevById = new Map(prev.map((n) => [n.id, n]));
      return topology.nodes.map((node, index) => {
        const existing = prevById.get(node.id);
        const live = statuses[node.id];
        const state: ServiceState | "datastore" =
          node.host_port === null ? "datastore" : live?.state ?? "healthy";

        return {
          ...(existing ?? {}),
          id: node.id,
          type: "service",
          position:
            existing?.position ??
            NODE_POSITIONS[node.id] ?? { x: index * 240, y: 155 },
          data: {
            label: node.name,
            hostPort: node.host_port,
            chaosEnabled: node.chaos_enabled,
            state,
            latencyMs: live ? live.latency_ms : null,
            isAttackTarget: activeTarget === node.id,
            isSelected: selectedService === node.id,
          },
        };
      });
    });
  }, [topology, statuses, activeTarget, selectedService, setNodes]);

  const edges = useMemo<Edge<TrafficEdgeData>[]>(() => {
    if (!topology) return [];
    const targetHardened =
      activeTarget !== null && Boolean(resilienceState[activeTarget]?.fallback);

    return topology.edges.map((edge) => {
      const srcState = statuses[edge.source]?.state;
      const tgtState = statuses[edge.target]?.state;
      const depCfg =
        edge.source === "orders" ? resilienceState[edge.target] : undefined;
      const isEdgeHardened = Boolean(depCfg?.fallback);
      const isTargetEdge = activeTarget !== null && edge.target === activeTarget;

      let mode: TrafficEdgeData["mode"] = "healthy";
      if (!isReplayMode && isTargetEdge && isEdgeHardened) {
        mode = "breaker_open";
      } else if (
        !isReplayMode &&
        edge.source === "gateway" &&
        edge.target === "orders" &&
        activeTarget !== null &&
        targetHardened &&
        srcState === "healthy"
      ) {
        mode = "fallback_ok";
      } else if (srcState === "down" || tgtState === "down") {
        mode = "down";
      } else if (
        srcState === "degraded" ||
        tgtState === "degraded" ||
        (!isReplayMode && isTargetEdge)
      ) {
        mode = "degraded";
      }

      const stroke =
        mode === "breaker_open" || mode === "degraded"
          ? "#f59e0b"
          : mode === "down"
          ? "#ef4444"
          : mode === "fallback_ok"
          ? "#14b8a6"
          : trafficActive
          ? "#10b981"
          : "#52525b";

      const latencyMs =
        statuses[edge.source]?.latency_ms ??
        statuses[edge.target]?.latency_ms ??
        null;

      return {
        id: `${edge.source}->${edge.target}`,
        source: edge.source,
        target: edge.target,
        type: "traffic",
        data: {
          mode,
          latencyMs,
          faultType: isTargetEdge ? activeAttackType : null,
          hardened: isEdgeHardened,
          timeoutMs: depCfg?.timeout_ms ?? null,
          trafficActive: !isReplayMode && trafficActive,
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: stroke,
          width: 15,
          height: 15,
        },
      };
    });
  }, [
    topology,
    statuses,
    activeTarget,
    activeAttackType,
    resilienceState,
    trafficActive,
    isReplayMode,
  ]);

  const healthyCount = topology
    ? topology.nodes.filter(
        (n) => n.host_port !== null && (statuses[n.id]?.state ?? "healthy") === "healthy"
      ).length
    : 0;
  const httpTotal = topology
    ? topology.nodes.filter((n) => n.host_port !== null).length
    : 0;

  return (
    <div className="relative h-full w-full bg-[#09090b]">
      {/* Subtle top-left topology metadata strip */}
      <div className="pointer-events-none absolute left-4 top-4 z-10 flex items-center gap-3 rounded-md border border-zinc-800 bg-[#111113]/95 px-3 py-1.5 text-xs text-zinc-400">
        <span className="font-mono font-medium text-zinc-200">
          {topology?.project ?? "shop"}
        </span>
        <span className="text-zinc-700">|</span>
        <span className="tabular-nums">
          {healthyCount}/{httpTotal} services healthy
        </span>
        {topology && (
          <>
            <span className="text-zinc-700">|</span>
            <span className="tabular-nums">{topology.edges.length} edges</span>
          </>
        )}
      </div>

      {isReplayMode && (
        <div className="pointer-events-none absolute right-4 top-4 z-10 flex items-center gap-2 rounded-md border border-blue-500/50 bg-[#111113]/95 px-3 py-1.5 text-xs font-medium text-blue-300">
          <span className="h-2 w-2 rounded-full bg-blue-500" />
          <span>REPLAY MODE</span>
        </div>
      )}

      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodeClick={(_evt, node) => onSelectService?.(node.id)}
        fitView
        fitViewOptions={{ padding: 0.24 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background
          variant={BackgroundVariant.Dots}
          color="#27272a"
          gap={24}
          size={1}
        />
        <Controls showInteractive={false} />
      </ReactFlow>

      {/* Clean status legend (bottom-right, clear of React Flow zoom controls) */}
      <div className="pointer-events-none absolute bottom-4 right-4 z-10 flex items-center gap-4 rounded-md border border-zinc-800 bg-[#111113]/95 px-3 py-1.5 text-[11px] text-zinc-400">
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-emerald-500" />
          Healthy (&lt;1s)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-amber-500" />
          Degraded (≥1s / probe fail)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-red-500" />
          Down (health fail)
        </span>
        <span className="text-zinc-700">|</span>
        <span className="text-zinc-500">Click node to inspect</span>
      </div>
    </div>
  );
}
