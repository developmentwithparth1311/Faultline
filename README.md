<div align="center">
  <img src="assets/logo.jpg" alt="Faultline Logo" width="280" />

  <h1>Faultline</h1>

  <p><strong>AI-driven chaos engineering &amp; autonomous resilience verification for Docker Compose apps.</strong></p>
  <p>
    Topology discovery · Real container &amp; network fault injection · Autonomous Red vs. Blue duels · Live SRE telemetry · Verified resilience fixes
  </p>

  <p>
    <a href="#architecture"><strong>Architecture</strong></a>
    &nbsp;·&nbsp;
    <a href="#key-capabilities"><strong>Capabilities</strong></a>
    &nbsp;·&nbsp;
    <a href="#quick-start"><strong>Quick Start</strong></a>
    &nbsp;·&nbsp;
    <a href="#api-reference"><strong>API Reference</strong></a>
    &nbsp;·&nbsp;
    <a href="#verification-checks"><strong>Tests</strong></a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11" />
    <img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Pydantic-v2-E92063?style=for-the-badge&logo=pydantic&logoColor=white" alt="Pydantic v2" />
    <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker Compose" />
    <img src="https://img.shields.io/badge/Toxiproxy-2.9.0-95BF47?style=for-the-badge&logo=shopify&logoColor=white" alt="Toxiproxy" />
    <img src="https://img.shields.io/badge/Redis-7--Alpine-DC382D?style=for-the-badge&logo=redis&logoColor=white" alt="Redis" />
    <img src="https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
    <img src="https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React 18" />
    <img src="https://img.shields.io/badge/TypeScript-5.x-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript" />
    <img src="https://img.shields.io/badge/Vite-6-646CFF?style=for-the-badge&logo=vite&logoColor=white" alt="Vite" />
    <img src="https://img.shields.io/badge/Tailwind_CSS-3-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind CSS" />
    <img src="https://img.shields.io/badge/React_Flow-v12-18181B?style=for-the-badge" alt="React Flow" />
  </p>
</div>

---

## Why Faultline?

Traditional chaos engineering tools break production or staging services and stop there — leaving teams to manually diagnose cascading failures, guess at mitigations, and re-test by hand.

**Faultline** closes the entire resilience verification loop:

**`Predict → Inject Real Faults → Observe Cascading Impact → Apply Resilience Switch → Rerun & Verify`**

It parses your Docker Compose topology, uses an LLM (with deterministic fallbacks) to predict where downstream failures will cascade, injects real Docker and Toxiproxy network faults into running containers, streams live health, checkout latency, Revenue at Risk, and 99.9% SRE error-budget burn rate over WebSockets, applies bounded timeout/fallback switches (never blindly retrying payment charges), and reruns the identical attack to prove recovery.

---

## Architecture

```mermaid
flowchart LR
    UI["React Dashboard (:5173)<br/>React Flow · Live Telemetry · War Room"]
    CTRL["Faultline Controller (:8000, Host)<br/>Discovery · Planner · Attacker · Monitor<br/>SRE Tracker · Duel Engine · Reporter · SQLite"]

    subgraph SHOP["Docker Compose Project: shop"]
        GW["gateway :8100"]
        ORD["orders :8101"]
        TP["Toxiproxy :8474<br/>:9001 / :9002"]
        INV["inventory :8102<br/>chaos.enabled=true"]
        PAY["payments :8103<br/>chaos.enabled=true"]
        RED["redis :6379"]
    end

    UI <-->|"REST + WebSocket (/ws)"| CTRL
    CTRL -->|"Docker SDK + Toxiproxy API<br/>500ms /health & /probe"| SHOP
    GW --> ORD
    ORD --> TP
    TP --> INV
    TP --> PAY
    INV --> RED
```

### Core Safety Guarantees

- **Strict container allowlist:** Faults may only target services explicitly labelled `chaos.enabled=true` (`payments`, `inventory`) inside Compose project `shop`. Attacking `gateway`, `orders`, `redis`, or any unlabelled container is rejected (`400`).
- **Single-fault concurrency lock:** Only one live attack or duel can run at a time (`409 Conflict` otherwise), with bounded durations (`15s` default, `30s` maximum).
- **Guaranteed cleanup:** Every fault reverts inside a `finally` block as well as on controller startup, shutdown, and `POST /api/reset`.
- **Safe resilience switches (no source code mutation):** Fixes toggle predefined runtime resilience switches (`timeout_ms` + `fallback`) on `orders` — accepting degraded orders as `pending` or `pending_stock_check` without blind payment retries (eliminating double-charge risk).
- **Deterministic AI fallbacks:** Every LLM step (planner, reporter, Red Team adversary, BYO-Compose risk advisor) enforces strict JSON + Pydantic validation, allowlist checks, and a 10 s timeout, falling back seamlessly to deterministic rule/template logic (`source: "fallback"`) if no API key is configured or a model fails.

---

## Key Capabilities

- **Live Service Map & Animated Traffic Pipes:** Real-time React Flow graph polling `/health` and `/probe` every 500 ms (`healthy` < 1 s, `degraded` ≥ 1 s or probe failure, `down` health failure) with SVG `<animateMotion>` traffic particles and visual **`BREAKER OPEN · FALLBACK`** circuit-breaker indicators.
- **Expanded Fault Arsenal:** Docker SDK `kill` and `pause` plus Toxiproxy `latency` (`+3000ms`), `jitter` (`1500 ± 1200ms`), `reset_peer` (TCP RST), and `bandwidth` (`1 KB/s`).
- **Autonomous Red vs. Blue Duel:** Multi-round adversarial mode where Red Team AI attacks an unhardened path, Blue Team diagnoses and deploys the resilience switch, verifies recovery, and Red Team adapts in Round 2 to target remaining weaknesses until the Resilience Grade reaches **`A+`**.
- **Live Store Traffic & SRE Error Budget:** Continuous `POST /checkout` traffic generator streaming a 30-tick latency sparkline, `$ Revenue at Risk`, rolling 60 s **99.9% Monthly SLO Burn Rate** (`time_to_exhaustion_min`), and **MTTR** tracking.
- **Live War Room Feed & Voice Brief:** Real-time incident feed with structured actor badges (`SRE-Monitor`, `Faultline-AI`, `Red-Team`, `Blue-Team`), MTTR resolution banners, and an optional muted-by-default browser `speechSynthesis` Voice Brief.
- **Live Docker Container Inspector:** Click any service node on the map to inspect real-time Docker CPU %, memory usage, uptime, and the last 25 timestamped container log lines — plus quick fault-injection controls for `chaos.enabled=true` services.
- **Natural-Language Scenario Mode, Code Diffs & Post-Mortems:** Type custom chaos scenarios (e.g., *"Black Friday payment slowdown"*), inspect suggested unified code diffs (`shop/orders/main.py`), export formatted Markdown post-mortems (`GET /api/experiments/{id}/postmortem`), and scrub through **Slow-Motion Cascade Replay** (`0.5x` / `1x`).
- **Bring-Your-Own-Compose Analyzer:** Paste any `docker-compose.yml` (or pick a built-in preset) for read-only topology discovery and top-3 single-point-of-failure predictions without touching local Docker containers.

---

## Quick Start

### Prerequisites

- **Docker Engine / Docker Desktop** with Compose v2
- **Python 3.11+**
- **Node.js 20+** and `npm`

### 1. Configure environment (optional for live LLM)

Faultline works out of the box with deterministic rule/template fallbacks. To enable live AI planning, reporting, and Compose analysis, create `.env` from `.env.example`:

```bash
cp .env.example .env
```

Example `.env` for Gemini (OpenAI, Groq, OpenRouter, Anthropic, and Ollama are also supported in `controller/llm.py`):

```env
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=your_api_key_here
```

### 2. One-command start (macOS / Linux)

```bash
./start.sh
```

This starts the `shop` Docker Compose stack, creates/uses `.venv` with pinned Python dependencies, installs `dashboard` dependencies if needed, launches the FastAPI controller on `:8000`, and starts the React dashboard on `:5173`.

### 3. Manual start (3 terminals)

```bash
# Terminal 1: start the 6-container demo shop stack
docker compose -f shop/docker-compose.yml up -d --build --wait

# Terminal 2: start the Faultline controller on http://localhost:8000
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r controller/requirements.txt
uvicorn controller.main:app --port 8000

# Terminal 3: start the React dashboard on http://localhost:5173
cd dashboard
npm install
npm run dev
```

Open **`http://localhost:5173`**, toggle **Live Store Traffic** on, and run **Ask AI → Attack → Apply Fix and Rerun** or launch a full **Red vs. Blue Duel**.

---

## API Reference

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Controller liveness check |
| `GET` | `/api/topology` | Parsed Compose service nodes & call edges |
| `POST` | `/api/plan` | AI / keyword-fallback experiment plan (optional `{"prompt": "..."}`) |
| `POST` | `/api/experiments` | Run allowlisted fault, observe impact, generate report & persist |
| `GET` | `/api/experiments/{id}` | Retrieve experiment result, report, code patch & replay timeline |
| `POST` | `/api/experiments/{id}/fix` | Apply recommended resilience switch, rerun & compare before/after |
| `GET` | `/api/experiments/{id}/postmortem` | Download formatted Markdown incident post-mortem |
| `POST` | `/api/duel/start` / `/stop` | Start or safely abort an autonomous Red vs. Blue duel |
| `POST` | `/api/audit` | Sequentially test all chaos-enabled targets |
| `GET` | `/api/scorecard` | Overall resilience grade (`F` → `A+`) & prediction accuracy |
| `POST` | `/api/traffic/start` / `/stop` | Toggle live background checkout traffic (`GET /api/traffic/status`) |
| `GET` | `/api/sre/status` | Rolling 60 s 99.9% SLO burn rate & MTTR |
| `GET` | `/api/resilience/state` | Current `orders` timeout & fallback settings |
| `GET` | `/api/services/{service}/inspect` | Live Docker CPU %, RAM MB, uptime & last 25 log lines |
| `POST` | `/api/analyze-compose` | Read-only topology & top-3 risk analysis for arbitrary Compose YAML |
| `POST` | `/api/reset` | Revert all faults, reset resilience switches, SRE window & traffic |
| `WS` | `/ws` | Real-time status, traffic, SRE, War Room, duel & lifecycle events |

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Controller** | Python 3.11, FastAPI, Uvicorn, Pydantic v2, `httpx`, Docker SDK for Python, PyYAML, `python-dotenv` |
| **Fault Injection & Data** | Toxiproxy (`ghcr.io/shopify/toxiproxy:2.9.0`), Redis (`redis:7-alpine`), SQLite (`sqlite3`) |
| **AI Integration** | Provider-agnostic JSON client (`controller/llm.py`) supporting Gemini, OpenAI, Anthropic, Groq, OpenRouter & Ollama |
| **Dashboard UI** | React 18, TypeScript, Vite, Tailwind CSS, React Flow (`@xyflow/react`), WebSockets |
| **Testing** | `pytest`, FastAPI `TestClient`, live Docker & Toxiproxy integration tests |

---

## Verification Checks

With the `shop` Compose stack running (`docker compose -f shop/docker-compose.yml up -d --wait`):

```bash
# Run full backend unit & live integration test suite
.venv/bin/pytest -v

# Type-check and build the frontend
cd dashboard && npm run build
```

---

## Repository Map

- `shop/`: 6-container Compose target app (`gateway`, `orders`, `inventory`, `payments`, `redis`, `toxiproxy`) with healthchecks, `/probe` endpoints, and `orders` resilience switches.
- `controller/`: FastAPI host controller — `discovery.py`, `attacker.py`, `monitor.py`, `traffic.py`, `sre.py`, `duel.py`, `planner.py`, `reporter.py`, `llm.py`, `store.py`, `models.py`, and `tests/`.
- `dashboard/`: React 18 + TypeScript + Vite + Tailwind + React Flow chaos console (`ServiceMap`, `TrafficEdge`, `TelemetryStrip`, `ReportPanel`, `WarRoomFeed`, `DuelArenaCard`, `ReplayBar`, `ContainerInspectorDrawer`, `ComposeAnalyzerModal`).
- `assets/`: Project brand logo.
- `start.sh`: One-command local launcher for Docker stack, controller, and dashboard.
