# Faultline

AI-driven chaos testing for Docker Compose applications.

Faultline reads an application's service topology, predicts failure modes, injects controlled faults in Docker, observes live impact, explains root causes, applies predefined resilience configurations, and reruns experiments to verify recovery.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r controller/requirements.txt
uvicorn controller.main:app --port 8000
```

Verify the controller is running:

```bash
curl http://localhost:8000/health
```
