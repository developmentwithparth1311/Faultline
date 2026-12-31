"""Google SRE 99.9% Error Budget Burn Rate and Incident MTTR tracker."""

import time
from collections import deque

from controller.models import SREStatus

MONTHLY_SLO_TARGET = 99.9
ALLOWED_ERROR_RATE = 0.001  # 0.1% error budget for 99.9% SLO
MONTHLY_BUDGET_MINUTES = 43.2  # 30 days * 24h * 60m * 0.001
DEFAULT_WINDOW_S = 60.0


class SRETracker:
    """Tracks rolling 60s error budget burn rate and active incident MTTR."""

    def __init__(self, window_s: float = DEFAULT_WINDOW_S) -> None:
        self._window_s = window_s
        self._samples: deque[tuple[float, bool]] = deque()
        self._incident_started_at: float | None = None
        self._last_mttr_s: float | None = None

    def _prune(self, now: float) -> None:
        cutoff = now - self._window_s
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def record_sample(self, failed: bool, now: float | None = None) -> SREStatus:
        """Record one request/probe outcome (failed=True/False) and return updated SRE status."""
        ts = now if now is not None else time.monotonic()
        self._samples.append((ts, failed))
        self._prune(ts)
        return self.status(now=ts)

    def mark_incident_start(self, now: float | None = None) -> bool:
        """Start incident MTTR clock if not already active. Returns True if newly started."""
        if self._incident_started_at is not None:
            return False
        self._incident_started_at = now if now is not None else time.monotonic()
        return True

    def mark_incident_resolved(self, now: float | None = None) -> float | None:
        """Stop incident MTTR clock and return elapsed seconds (or None if no active incident)."""
        if self._incident_started_at is None:
            return None
        ts = now if now is not None else time.monotonic()
        mttr = round(max(0.1, ts - self._incident_started_at), 1)
        self._incident_started_at = None
        self._last_mttr_s = mttr
        return mttr

    def status(self, now: float | None = None) -> SREStatus:
        """Compute current error rate, burn rate, and time-to-exhaustion."""
        ts = now if now is not None else time.monotonic()
        self._prune(ts)
        total = len(self._samples)
        if total == 0:
            return SREStatus(
                sla_target=MONTHLY_SLO_TARGET,
                error_rate=0.0,
                burn_rate=0.0,
                time_to_exhaustion_min=None,
                status="nominal",
                sample_count=0,
                active_incident=self._incident_started_at is not None,
                last_mttr_s=self._last_mttr_s,
            )

        failed = sum(1 for _, is_fail in self._samples if is_fail)
        error_rate = round(failed / total, 4)
        burn_rate = round(min(1000.0, error_rate / ALLOWED_ERROR_RATE), 1)
        tte = round(MONTHLY_BUDGET_MINUTES / burn_rate, 2) if burn_rate > 0 else None

        if burn_rate >= 14.4:
            sre_state = "critical"
        elif burn_rate >= 2.0:
            sre_state = "warning"
        else:
            sre_state = "nominal"

        return SREStatus(
            sla_target=MONTHLY_SLO_TARGET,
            error_rate=error_rate,
            burn_rate=burn_rate,
            time_to_exhaustion_min=tte,
            status=sre_state,
            sample_count=total,
            active_incident=self._incident_started_at is not None,
            last_mttr_s=self._last_mttr_s,
        )

    def reset(self) -> SREStatus:
        """Clear rolling error samples and active incident timer."""
        self._samples.clear()
        self._incident_started_at = None
        self._last_mttr_s = None
        return self.status()
