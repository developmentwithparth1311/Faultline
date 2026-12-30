import { useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { analyzeCompose } from "../api";
import type {
  ComposeAnalysisResult,
  RiskSeverity,
  ServiceNodeModel,
  TopologyEdgeModel,
} from "../types";

interface ComposeAnalyzerModalProps {
  onClose: () => void;
}

const SAMPLE_PRESETS: { label: string; yaml: string }[] = [
  {
    label: "Fintech Payment Stack",
    yaml: `name: fintech-pay
services:
  api-gateway:
    image: nginx:alpine
    ports: ["8080:80"]
    depends_on: [checkout, auth]
  auth:
    image: acme/auth:latest
    environment:
      - REDIS_URL=redis://redis:6379
    depends_on: [redis]
  checkout:
    image: acme/checkout:latest
    environment:
      - LEDGER_URL=http://ledger:8000
      - PAYMENTS_URL=http://payments:8000
    depends_on: [ledger, payments]
  ledger:
    image: acme/ledger:latest
    depends_on: [postgres]
  payments:
    image: acme/payments:latest
  postgres:
    image: postgres:16-alpine
  redis:
    image: redis:7-alpine`,
  },
  {
    label: "SaaS Auth + API",
    yaml: `name: saas-platform
services:
  web:
    image: acme/web:latest
    ports: ["3000:3000"]
    depends_on: [api]
  api:
    image: acme/api:latest
    environment:
      - AUTH_URL=http://auth-service:8080
      - BILLING_URL=http://billing:8081
    depends_on: [auth-service, billing, postgres]
  auth-service:
    image: acme/auth:latest
    depends_on: [redis]
  billing:
    image: acme/billing:latest
    depends_on: [postgres]
  postgres:
    image: postgres:16-alpine
  redis:
    image: redis:7-alpine`,
  },
  {
    label: "Event Pipeline",
    yaml: `name: analytics-ingest
services:
  edge-api:
    image: acme/edge:latest
    ports: ["8000:8000"]
    depends_on: [ingest-worker, auth]
  auth:
    image: acme/auth:latest
    depends_on: [redis]
  ingest-worker:
    image: acme/worker:latest
    depends_on: [kafka, warehouse-db]
  kafka:
    image: bitnami/kafka:3.7
  warehouse-db:
    image: clickhouse/clickhouse-server:latest
  redis:
    image: redis:7-alpine`,
  },
];

interface AdvisoryNodeData extends Record<string, unknown> {
  label: string;
  severity: RiskSeverity | null;
}

const SEVERITY_BADGE: Record<RiskSeverity, string> = {
  high: "border-red-500/40 bg-red-500/15 text-red-400",
  medium: "border-amber-500/40 bg-amber-500/15 text-amber-400",
  low: "border-zinc-700 bg-zinc-800 text-zinc-300",
};

function AdvisoryNode({ data }: NodeProps<Node<AdvisoryNodeData>>) {
  const borderClass =
    data.severity === "high"
      ? "border-red-500/60"
      : data.severity === "medium"
      ? "border-amber-500/50"
      : "border-zinc-800";

  const barClass =
    data.severity === "high"
      ? "bg-red-500"
      : data.severity === "medium"
      ? "bg-amber-500"
      : "bg-zinc-600";

  return (
    <div
      className={`min-w-[155px] overflow-hidden rounded-lg border bg-[#111113] ${borderClass}`}
    >
      <div className={`h-[2px] w-full ${barClass}`} />
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2 !w-2 !border-zinc-700 !bg-zinc-500"
      />
      <div className="flex items-center justify-between gap-2 px-3 py-2.5">
        <span className="font-mono text-xs font-semibold text-zinc-100">
          {data.label}
        </span>
        {data.severity && (
          <span
            className={`rounded border px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase ${
              SEVERITY_BADGE[data.severity]
            }`}
          >
            {data.severity}
          </span>
        )}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        className="!h-2 !w-2 !border-zinc-700 !bg-zinc-500"
      />
    </div>
  );
}

const advisoryNodeTypes = { advisory: AdvisoryNode };

function computeLayeredPositions(
  nodes: ServiceNodeModel[],
  edges: TopologyEdgeModel[]
): Record<string, { x: number; y: number }> {
  const inDegree: Record<string, number> = {};
  const outgoing: Record<string, string[]> = {};
  for (const n of nodes) {
    inDegree[n.id] = 0;
    outgoing[n.id] = [];
  }
  for (const e of edges) {
    if (e.target in inDegree) inDegree[e.target] += 1;
    if (e.source in outgoing) outgoing[e.source].push(e.target);
  }

  const depth: Record<string, number> = {};
  const queue = nodes.filter((n) => inDegree[n.id] === 0).map((n) => n.id);
  if (queue.length === 0 && nodes.length > 0) queue.push(nodes[0].id);
  for (const id of queue) depth[id] = 0;

  while (queue.length > 0) {
    const cur = queue.shift()!;
    for (const nxt of outgoing[cur] ?? []) {
      const nextDepth = (depth[cur] ?? 0) + 1;
      if (depth[nxt] === undefined || nextDepth > depth[nxt]) {
        depth[nxt] = nextDepth;
        queue.push(nxt);
      }
    }
  }

  const columns: Record<number, string[]> = {};
  for (const n of nodes) {
    const col = depth[n.id] ?? 0;
    if (!columns[col]) columns[col] = [];
    columns[col].push(n.id);
  }

  const positions: Record<string, { x: number; y: number }> = {};
  for (const [colStr, ids] of Object.entries(columns)) {
    const col = Number(colStr);
    ids.forEach((id, row) => {
      positions[id] = { x: 24 + col * 215, y: 24 + row * 92 };
    });
  }
  return positions;
}

export function ComposeAnalyzerModal({ onClose }: ComposeAnalyzerModalProps) {
  const [yamlText, setYamlText] = useState(SAMPLE_PRESETS[0].yaml);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ComposeAnalysisResult | null>(null);

  const handleAnalyze = async (overrideYaml?: string) => {
    const content = overrideYaml ?? yamlText;
    if (!content.trim()) return;
    setError(null);
    setLoading(true);
    try {
      const data = await analyzeCompose(content);
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze YAML");
    } finally {
      setLoading(false);
    }
  };

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!result) return { flowNodes: [], flowEdges: [] };
    const riskBySvc: Record<string, RiskSeverity> = {};
    for (const r of result.risks) {
      if (!riskBySvc[r.service]) riskBySvc[r.service] = r.severity;
    }
    const positions = computeLayeredPositions(result.nodes, result.edges);
    const fNodes: Node<AdvisoryNodeData>[] = result.nodes.map((n) => ({
      id: n.id,
      type: "advisory",
      position: positions[n.id] ?? { x: 0, y: 0 },
      data: {
        label: n.name,
        severity: riskBySvc[n.id] ?? null,
      },
    }));
    const fEdges: Edge[] = result.edges.map((e) => {
      const sev = riskBySvc[e.target];
      const stroke =
        sev === "high" ? "#ef4444" : sev === "medium" ? "#f59e0b" : "#52525b";
      return {
        id: `${e.source}->${e.target}`,
        source: e.source,
        target: e.target,
        style: { stroke, strokeWidth: 1.5 },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: stroke,
          width: 14,
          height: 14,
        },
      };
    });
    return { flowNodes: fNodes, flowEdges: fEdges };
  }, [result]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex h-[86vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border border-zinc-800 bg-[#0d0d10]">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-zinc-800 bg-[#111113] px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">
              Analyze Any Compose Architecture
            </h2>
            <p className="text-xs text-zinc-500">
              Paste any docker-compose.yml for instant graph discovery &amp; AI
              failure-mode prediction (read-only · never touches local Docker).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-300 hover:bg-zinc-800 hover:text-zinc-100"
          >
            Close
          </button>
        </div>

        {/* Modal Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
          {/* Left: YAML Input & Presets */}
          <div className="flex min-h-0 flex-col border-b border-zinc-800 p-4 lg:col-span-5 lg:border-b-0 lg:border-r">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Sample Presets
              </span>
            </div>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {SAMPLE_PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => {
                    setYamlText(preset.yaml);
                    handleAnalyze(preset.yaml);
                  }}
                  className="rounded border border-zinc-800 bg-[#111113] px-2.5 py-1 text-[11px] font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-zinc-100"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <textarea
              id="compose-yaml"
              name="compose-yaml"
              value={yamlText}
              onChange={(e) => setYamlText(e.target.value)}
              spellCheck={false}
              className="min-h-0 flex-1 resize-none rounded-lg border border-zinc-800 bg-[#09090b] p-3 font-mono text-xs leading-relaxed text-zinc-200 outline-none focus:border-blue-500"
              placeholder="Paste docker-compose.yml here..."
            />

            {error && (
              <div className="mt-2 rounded border border-red-500/40 bg-red-950/30 px-3 py-1.5 text-xs text-red-300">
                {error}
              </div>
            )}

            <button
              type="button"
              onClick={() => handleAnalyze()}
              disabled={loading || !yamlText.trim()}
              className="mt-3 rounded-md bg-blue-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-blue-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
            >
              {loading ? "Analyzing Architecture..." : "Analyze Architecture"}
            </button>
          </div>

          {/* Right: Parsed Graph & Top 3 Predicted Risks */}
          <div className="flex min-h-0 flex-col lg:col-span-7">
            {!result ? (
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                <p className="text-sm font-medium text-zinc-300">
                  No architecture analyzed yet
                </p>
                <p className="mt-1 max-w-sm text-xs text-zinc-500">
                  Click a sample preset or paste your own{" "}
                  <code className="font-mono text-zinc-300">
                    docker-compose.yml
                  </code>{" "}
                  and click <strong>Analyze Architecture</strong>.
                </p>
              </div>
            ) : (
              <>
                {/* Graph preview */}
                <div className="relative h-[46%] min-h-[220px] border-b border-zinc-800 bg-[#09090b]">
                  <div className="pointer-events-none absolute left-3 top-3 z-10 flex items-center gap-2 rounded border border-zinc-800 bg-[#111113]/95 px-2.5 py-1 text-[11px] text-zinc-400">
                    <span className="font-mono font-medium text-zinc-200">
                      {result.project}
                    </span>
                    <span className="text-zinc-700">|</span>
                    <span>{result.nodes.length} services</span>
                    <span className="text-zinc-700">|</span>
                    <span className="uppercase">{result.source}</span>
                  </div>
                  <ReactFlow
                    nodes={flowNodes}
                    edges={flowEdges}
                    nodeTypes={advisoryNodeTypes}
                    fitView
                    fitViewOptions={{ padding: 0.2 }}
                    proOptions={{ hideAttribution: true }}
                  >
                    <Background
                      variant={BackgroundVariant.Dots}
                      color="#27272a"
                      gap={20}
                      size={1}
                    />
                  </ReactFlow>
                </div>

                {/* Top 3 Predicted Risks */}
                <div className="flex-1 space-y-2.5 overflow-y-auto p-4">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                    Top {result.risks.length} Predicted Failure Modes
                  </div>
                  {result.risks.map((risk, idx) => (
                    <div
                      key={`${risk.service}-${idx}`}
                      className="rounded-lg border border-zinc-800 bg-[#111113] p-3.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                              SEVERITY_BADGE[risk.severity]
                            }`}
                          >
                            {risk.severity}
                          </span>
                          <span className="font-mono text-xs font-semibold text-blue-400">
                            {risk.service}
                          </span>
                          <span className="text-xs font-medium text-zinc-200">
                            — {risk.title}
                          </span>
                        </div>
                      </div>

                      <p className="mt-2 text-xs leading-relaxed text-zinc-300">
                        {risk.impact}
                      </p>

                      {risk.affected_services.length > 0 && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="text-zinc-500">Blast radius:</span>
                          {risk.affected_services.map((svc) => (
                            <span
                              key={svc}
                              className="rounded border border-zinc-800 bg-[#09090b] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300"
                            >
                              {svc}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="mt-2 rounded border border-zinc-800/80 bg-[#09090b] px-2.5 py-1.5 text-[11px] text-zinc-300">
                        <span className="font-medium text-blue-400">
                          Recommendation:{" "}
                        </span>
                        {risk.recommendation}
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
