# Faultline: AI-driven chaos testing for Docker apps

## 0. Instructions for coding agents (read first)

You are building this project from this file. Follow these rules.

1. Build **one phase at a time**, in order. Do not start the next phase until every check in "Done when" passes.
2. After each phase, run its tests, report the results, commit, and **stop for human review**.
3. Do not add features, services or libraries that are not listed here without asking.
4. Use the names, ports, paths and JSON shapes in this file exactly.
5. Never commit secrets. Keys go in `.env` (gitignored); keep `.env.example` up to date.
6. If a check fails, fix it. Do not weaken or delete the test.
7. Attacks may only touch containers labelled `chaos.enabled=true` in Compose project `shop`.

## 1. Context

- **Competition:** Hack-Mas, an online student hackathon on Devfolio: https://hack-mas.devfolio.co/overview
- **Dates:** 30-31 December 2026. Confirm the exact submission deadline on Devfolio before starting.
- **Priority:** a reliable live demo over extra features.

## 2. What we are building

A tool that reads an app's architecture, uses AI to predict where it is weak, breaks it on purpose in Docker, watches what fails, reports why, applies a fix and reruns the same attack to prove the improvement.

Chaos tools already exist (Chaos Monkey, Gremlin, Chaos Mesh). Our angle is the loop: **predict -> attack -> compare with reality -> fix -> verify**.

### Demo story
1. The dashboard shows a healthy shop as a service map.
2. AI says: "If `payments` is slow, checkout will hang."
3. We run the attack. `orders` and `gateway` turn amber.
4. The report explains the cause (no timeout, no fallback).
5. We apply the fix and rerun. Checkout stays up and returns `pending`.

### Out of scope
Kubernetes, user accounts, attacking arbitrary or remote apps, AI editing source code. Fixes are **predefined resilience switches** that the AI chooses from. Say this honestly in the pitch.

## 3. Tech stack

| Area | Choice |
|---|---|
| Language (backend) | Python 3.11 |
| APIs | FastAPI, Uvicorn, Pydantic v2 |
| HTTP client | httpx |
| Docker control | Docker SDK for Python (`docker`) |
| Compose parsing | PyYAML |
| Network faults | Toxiproxy (`ghcr.io/shopify/toxiproxy:2.9.0`) |
| Cache | Redis (`redis:7-alpine`) |
| Run history | SQLite (stdlib `sqlite3`) |
| AI | Any LLM with JSON output, behind `llm.py`; env `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` |
| Frontend | React 18, TypeScript, Vite |
| Service map | React Flow (`@xyflow/react`) |
| Styling | Tailwind CSS |
| Live updates | WebSocket |
| Tests | pytest |
| Runtime | Docker Desktop / Docker Engine with Compose v2, Node 20 |

Pin the resolved versions in `requirements.txt` and `package-lock.json`.

## 4. Architecture

```
React dashboard (:5173)
        | REST + WebSocket
Controller (:8000, runs on the HOST, not in a container)
   |-- discovery   reads shop/docker-compose.yml
   |-- planner     LLM, with rule-based fallback
   |-- attacker    Docker SDK + Toxiproxy API
   |-- monitor     polls /health and /probe
   |-- reporter    LLM, with template fallback
   |-- store       SQLite
        |
Compose project "shop"
   gateway -> orders -> (toxiproxy) -> inventory -> redis
                     -> (toxiproxy) -> payments
```

### Demo services

| Service | Host port | Container port | Job |
|---|---|---|---|
| gateway | 8100 | 8000 | `POST /checkout` -> orders |
| orders | 8101 | 8000 | reserves stock, then charges |
| inventory | 8102 | 8000 | stock stored in redis |
| payments | 8103 | 8000 | fake charge |
| redis | - | 6379 | data |
| toxiproxy | 8474 | 8474 | fault injection API |

`orders` calls `http://toxiproxy:9001` (inventory) and `http://toxiproxy:9002` (payments).

`shop/toxiproxy.json`:
```json
[
  {"name": "inventory", "listen": "0.0.0.0:9001", "upstream": "inventory:8000"},
  {"name": "payments", "listen": "0.0.0.0:9002", "upstream": "payments:8000"}
]
```
Toxiproxy command: `-host=0.0.0.0 -config=/config/toxiproxy.json`

### Every service exposes
- `GET /health`: liveness only, never calls dependencies.
- `GET /probe`: exercises dependencies with **no side effects**; returns 200 or 503.

Probe timeout in the monitor is 2 s.

| State | Meaning | Colour |
|---|---|---|
| `healthy` | health and probe OK, under 1 s | green |
| `degraded` | health OK, probe fails or takes 1 s or more | amber |
| `down` | health fails | red |

### Deliberate weaknesses and fixes
Initially `orders` has no timeout and no fallback on downstream calls.

`POST /admin/resilience` on orders:
```json
{"dependency": "payments", "timeout_ms": 800, "fallback": true}
```
- `payments` fallback: accept the order as `pending`. **Do not blindly retry charges** (double-charge risk).
- `inventory` fallback: accept the order as `pending_stock_check`.
- With fallback on, `orders /probe` returns 200 when it can still serve the request, within 1 s.
- `POST /admin/reset` returns orders to the weak state.

## 5. Controller contract

### Attacks
| Type | Implementation | Revert |
|---|---|---|
| `kill` | `container.kill()` | `container.start()` |
| `pause` | `container.pause()` | `container.unpause()` |
| `latency` | add Toxiproxy toxic `latency`, 3000 ms | delete the toxic |

Targets: `inventory` and `payments` only. Find containers by the labels `com.docker.compose.project=shop` and `com.docker.compose.service=<name>`.

Safety rules:
- Allowlist check before every attack.
- One attack at a time (return 409 otherwise).
- Duration 15 s by default, 30 s maximum.
- Revert in a `finally` block, and also on controller startup and shutdown.

### REST and WebSocket
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/topology` | nodes and edges |
| POST | `/api/plan` | AI suggests an experiment |
| POST | `/api/experiments` | run `{type, target, duration_s}` |
| GET | `/api/experiments/{id}` | result and report |
| POST | `/api/experiments/{id}/fix` | apply recommended fix |
| POST | `/api/reset` | revert attacks and fixes |
| WS | `/ws` | live events |

### Data shapes
Plan:
```json
{"type": "latency", "target": "payments", "duration_s": 15,
 "hypothesis": "Checkout will hang", "predicted_impact": ["orders", "gateway"]}
```
Result:
```json
{"id": "uuid", "plan": {}, "observed_impact": ["orders", "gateway"],
 "prediction_score": 1.0, "recovered": true,
 "report": {"summary": "", "root_cause": "", "evidence": [],
            "fix": {"dependency": "payments", "timeout_ms": 800, "fallback": true}}}
```
`observed_impact` = services that left `healthy`, excluding the target.
`prediction_score` = size of (predicted ∩ observed) / size of (predicted ∪ observed); 1.0 if both are empty.

WebSocket event:
```json
{"event": "status", "service": "orders", "state": "degraded", "latency_ms": 2000, "ts": "ISO-8601"}
```
Other events: `attack_started`, `attack_stopped`, `report_ready`.

### AI rules
- Send only topology, service descriptions and probe data.
- Require JSON and validate with Pydantic.
- Reject targets, types or fixes outside the allowlist.
- On error, invalid output or 10 s timeout, use the rule-based planner and template report, and mark the result `source: "fallback"`.

## 6. Repository layout

```
.
├── project.md
├── README.md
├── .env.example
├── shop/
│   ├── docker-compose.yml
│   ├── toxiproxy.json
│   ├── gateway/  orders/  inventory/  payments/   (main.py, Dockerfile, requirements.txt)
├── controller/
│   ├── main.py discovery.py attacker.py monitor.py planner.py
│   ├── reporter.py llm.py store.py models.py
│   ├── requirements.txt
│   └── tests/
└── dashboard/   (Vite + React + TS)
```

## 7. Phases

### Phase 0: Scaffold
- [x] Create the layout, `.gitignore`, `.env.example`, README stub.
- [x] Python virtual environment and controller `GET /health`.

**Done when:** `uvicorn controller.main:app --port 8000` starts and `curl localhost:8000/health` returns 200.

### Phase 1: Demo shop
- [ ] Four services, redis, toxiproxy, Compose file with `name: shop` and healthchecks.
- [ ] Label `inventory` and `payments` with `chaos.enabled=true`.
- [ ] Weak and fixed behaviour in `orders`.

**Done when:**
`docker compose -f shop/docker-compose.yml up -d --build` is healthy, and
`curl -X POST localhost:8100/checkout -H "Content-Type: application/json" -d '{"item":"book","qty":1}'` returns a confirmed order.

### Phase 2: Discovery
- [ ] Parse Compose into nodes and edges. Declare call edges with the label `chaos.calls` (for example `inventory,payments`), since proxy URLs hide the real target.
- [ ] `GET /api/topology`.

**Done when:** pytest confirms the edges gateway->orders, orders->inventory, orders->payments, inventory->redis.

### Phase 3: Attack engine
- [ ] `kill`, `pause`, `latency` with all safety rules.

**Done when:** an integration test runs each attack, confirms the effect and confirms full recovery. Attacking `gateway` is rejected.

### Phase 4: Monitor and results
- [ ] Poll every 500 ms, emit WebSocket events, save experiments to SQLite.
- [ ] Compute `observed_impact` and `recovered`.

**Done when:** killing `payments` marks payments `down` and `orders` and `gateway` `degraded`, then all return to `healthy` within 20 s of revert.

### Phase 5: AI planner and reporter
- [ ] `llm.py`, planner, reporter, fallbacks, prediction score.

**Done when:** tests pass with a mocked LLM (valid, invalid and timeout cases), and one real call succeeds.

### Phase 6: Fix and verify
- [ ] Fix endpoint, rerun with the same plan, before/after comparison.
- [ ] Reset endpoint.

**Done when:** `latency` on payments degrades checkout before the fix, and after the fix checkout returns `pending` in under 1.5 s.

### Phase 7: Dashboard
- [ ] Service map with live colours.
- [ ] Buttons: Ask AI, Attack, Apply Fix and Rerun, Reset.
- [ ] Report panel, predicted vs observed, before/after.

**Done when:** the full demo story runs from the browser without using a terminal.

### Phase 8: Demo and submission
- [ ] One-command start script and README with screenshots.
- [ ] Run the demo three times from a clean reset.
- [ ] Record a backup video and write the Devfolio submission.

**Done when:** a clean clone starts by following only the README.

## 8. If time runs short
Cut in this order:
1. Run history screen
2. `pause` attack
3. `inventory` attacks
4. LLM report (use the template)

**Minimum demo:** latency on payments -> map turns amber -> fix -> rerun stays up.
