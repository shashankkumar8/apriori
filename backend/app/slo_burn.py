"""
Google SRE Multi-Window, Multi-Burn-Rate Error-Budget Calculator & Transactional Inbox Helper.

Computes live CUJ availability SLI, remaining 30-day error budget, and fast/slow burn rates
directly from timestamped request outcomes so `GET /api/admin/slo-status` exposes real SRE
burn-rate telemetry without requiring an external Prometheus server during Round 1 demos.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any


class RollingSLOBurnTracker:
    """Tracks timestamped (epoch_sec, is_5xx) outcomes for Google SRE burn-rate evaluation."""

    def __init__(self, slo_target: float = 0.999, max_events: int = 50_000) -> None:
        self.slo_target = float(slo_target)
        self.error_budget = max(1e-6, 1.0 - self.slo_target)
        self._events: deque[tuple[float, bool]] = deque(maxlen=max_events)
        self._lock = threading.Lock()

    def record(self, status_code: int, now: float | None = None) -> None:
        ts = time.time() if now is None else float(now)
        is_err = int(status_code) >= 500
        with self._lock:
            self._events.append((ts, is_err))

    def _window_stats(self, window_sec: float, now: float) -> tuple[int, int, float]:
        cutoff = now - window_sec
        total = 0
        errors = 0
        for ts, is_err in reversed(self._events):
            if ts < cutoff:
                break
            total += 1
            if is_err:
                errors += 1
        ratio = (errors / total) if total > 0 else 0.0
        return total, errors, ratio

    def evaluate(self, now: float | None = None) -> dict[str, Any]:
        t = time.time() if now is None else float(now)
        with self._lock:
            n_5m, e_5m, r_5m = self._window_stats(300.0, t)
            n_30m, e_30m, r_30m = self._window_stats(1800.0, t)
            n_1h, e_1h, r_1h = self._window_stats(3600.0, t)
            n_6h, e_6h, r_6h = self._window_stats(21600.0, t)

        burn_5m = r_5m / self.error_budget
        burn_30m = r_30m / self.error_budget
        burn_1h = r_1h / self.error_budget
        burn_6h = r_6h / self.error_budget

        # Google SRE Workbook multi-window multi-burn-rate thresholds (99.9% 30d SLO)
        fast_burn_page = (n_1h >= 20) and (burn_1h >= 14.4) and (burn_5m >= 14.4)
        med_burn_page = (n_6h >= 20) and (burn_6h >= 6.0) and (burn_30m >= 6.0)

        if fast_burn_page:
            alert_state = "PAGE_FAST_BURN"
        elif med_burn_page:
            alert_state = "PAGE_MEDIUM_BURN"
        else:
            alert_state = "HEALTHY"

        return {
            "slo_target": self.slo_target,
            "error_budget_ratio": round(self.error_budget, 6),
            "alert_state": alert_state,
            "windows": {
                "5m": {"requests": n_5m, "errors_5xx": e_5m, "error_ratio": round(r_5m, 5), "burn_rate": round(burn_5m, 2)},
                "30m": {"requests": n_30m, "errors_5xx": e_30m, "error_ratio": round(r_30m, 5), "burn_rate": round(burn_30m, 2)},
                "1h": {"requests": n_1h, "errors_5xx": e_1h, "error_ratio": round(r_1h, 5), "burn_rate": round(burn_1h, 2)},
                "6h": {"requests": n_6h, "errors_5xx": e_6h, "error_ratio": round(r_6h, 5), "burn_rate": round(burn_6h, 2)},
            },
        }


def inbox_already_processed(cur: Any, event_id: str, consumer_group: str, channel: str) -> bool:
    """Checks SAP/ERP Transactional Inbox table before executing a side-effecting webhook/WA dispatch."""
    cur.execute(
        """
        SELECT 1 FROM public.inbox_processed_events
        WHERE event_id = %s AND consumer_group = %s AND channel = %s
        LIMIT 1;
        """,
        (event_id, consumer_group, channel),
    )
    return cur.fetchone() is not None


def record_inbox_processed(
    cur: Any,
    event_id: str,
    consumer_group: str,
    channel: str,
    outcome_status: str = "DISPATCHED",
) -> None:
    """Marks an event_id + consumer_group + channel idempotently processed inside PostgreSQL."""
    cur.execute(
        """
        INSERT INTO public.inbox_processed_events (event_id, consumer_group, channel, outcome_status)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (event_id, consumer_group, channel) DO NOTHING;
        """,
        (event_id, consumer_group, channel, outcome_status),
    )


slo_burn_tracker = RollingSLOBurnTracker(slo_target=0.999)
