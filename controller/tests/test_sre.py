"""Tests for Google SRE Error Budget Burn Rate and MTTR tracking."""

from fastapi.testclient import TestClient

from controller.main import app
from controller.sre import SRETracker


def test_sre_tracker_nominal_warning_critical_and_window_expiry() -> None:
    tracker = SRETracker(window_s=60.0)

    # Empty -> nominal
    st0 = tracker.status(now=100.0)
    assert st0.status == "nominal"
    assert st0.burn_rate == 0.0
    assert st0.time_to_exhaustion_min is None

    # 100 healthy samples -> nominal
    for i in range(100):
        tracker.record_sample(failed=False, now=100.0 + i * 0.1)
    st_ok = tracker.status(now=110.0)
    assert st_ok.status == "nominal"
    assert st_ok.burn_rate == 0.0

    # Add 1 failure out of ~101 (~0.99% error rate -> ~9.9x burn rate -> warning)
    st_warn = tracker.record_sample(failed=True, now=111.0)
    assert st_warn.status == "warning"
    assert 2.0 <= st_warn.burn_rate < 14.4
    assert st_warn.time_to_exhaustion_min is not None

    # Add 5 more failures (~5.7% error rate -> ~57x burn rate -> critical)
    for i in range(5):
        st_crit = tracker.record_sample(failed=True, now=112.0 + i * 0.1)
    assert st_crit.status == "critical"
    assert st_crit.burn_rate >= 14.4
    assert st_crit.time_to_exhaustion_min is not None
    assert st_crit.time_to_exhaustion_min < 3.0

    # After 60s window expires, burn rate returns to 0x nominal
    st_expired = tracker.status(now=200.0)
    assert st_expired.sample_count == 0
    assert st_expired.status == "nominal"
    assert st_expired.burn_rate == 0.0


def test_sre_mttr_tracking_and_reset() -> None:
    tracker = SRETracker()
    assert tracker.mark_incident_start(now=10.0) is True
    assert tracker.mark_incident_start(now=12.0) is False
    mttr = tracker.mark_incident_resolved(now=26.4)
    assert mttr == 16.4
    assert tracker.status(now=27.0).last_mttr_s == 16.4

    reset_st = tracker.reset()
    assert reset_st.last_mttr_s is None
    assert reset_st.active_incident is False


def test_sre_status_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/sre/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sla_target"] == 99.9
    assert data["status"] in {"nominal", "warning", "critical"}
