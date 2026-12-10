"""Prometheus metrics for Grafana, without an extra package.

GET /metrics returns every counter and histogram in the Prometheus text format. Prometheus reads
it every 15 s; Grafana draws it (see monitoring/). Everything lives in this one process (the app
runs one uvicorn worker), so plain dicts are enough.

    inc("bookings_total", ok="true")
    observe("hms_request_seconds", 0.8, path="/appointments")
"""

import logging
import re
import threading
from collections import defaultdict

# Seconds: phone replies, HTTP requests and HMS calls all fall between 50 ms and a minute.
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 13.0, 30.0, 60.0)

HELP = {
    "http_requests_total": "HTTP requests by route, method and status.",
    "http_request_seconds": "HTTP request duration.",
    "calls_active": "Phone calls in progress.",
    "calls_total": "Finished phone calls by end reason.",
    "voice_reply_seconds": "Agent reply timing (stage=model_first_output|first_voice|total).",
    "bookings_total": "Booking attempts by result.",
    "hms_request_seconds": "Smart Hospital API call duration.",
    "hms_errors_total": "Smart Hospital API failures.",
    "log_events_total": "Warnings and errors written to the log, by logger and event.",
}

_lock = threading.Lock()
_counters: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
_gauges: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
_hists: dict[str, dict[tuple[tuple[str, str], ...], list[float]]] = defaultdict(dict)


def _key(labels: dict[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((k, str(v)) for k, v in labels.items()))


def inc(name: str, amount: float = 1.0, **labels: str) -> None:
    with _lock:
        series = _counters[name]
        key = _key(labels)
        series[key] = series.get(key, 0.0) + amount


def gauge_add(name: str, amount: float, **labels: str) -> None:
    with _lock:
        series = _gauges[name]
        key = _key(labels)
        series[key] = series.get(key, 0.0) + amount


def observe(name: str, seconds: float, **labels: str) -> None:
    """One duration. Stored as bucket counts + sum + count (a Prometheus histogram)."""
    with _lock:
        series = _hists[name]
        key = _key(labels)
        h = series.get(key)
        if h is None:
            h = series[key] = [0.0] * (len(BUCKETS) + 2)  # buckets..., sum, count
        for i, bound in enumerate(BUCKETS):
            if seconds <= bound:
                h[i] += 1
        h[-2] += seconds
        h[-1] += 1


def _esc(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _fmt(labels: tuple[tuple[str, str], ...], extra: tuple[tuple[str, str], ...] = ()) -> str:
    pairs = labels + extra
    if not pairs:
        return ""
    return "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in pairs) + "}"


def render() -> str:
    """Everything in the Prometheus text exposition format."""
    out: list[str] = []
    with _lock:
        for kind, store in (("counter", _counters), ("gauge", _gauges)):
            for name, series in sorted(store.items()):
                out.append(f"# HELP {name} {HELP.get(name, name)}")
                out.append(f"# TYPE {name} {kind}")
                out += [f"{name}{_fmt(k)} {v:g}" for k, v in sorted(series.items())]
        for name, hseries in sorted(_hists.items()):
            out.append(f"# HELP {name} {HELP.get(name, name)}")
            out.append(f"# TYPE {name} histogram")
            for k, h in sorted(hseries.items()):
                for i, bound in enumerate(BUCKETS):
                    out.append(f"{name}_bucket{_fmt(k, (('le', f'{bound:g}'),))} {h[i]:g}")
                out.append(f"{name}_bucket{_fmt(k, (('le', '+Inf'),))} {h[-1]:g}")
                out.append(f"{name}_sum{_fmt(k)} {h[-2]:g}")
                out.append(f"{name}_count{_fmt(k)} {h[-1]:g}")
    return "\n".join(out) + "\n"


def reset() -> None:
    """Tests only."""
    with _lock:
        _counters.clear()
        _gauges.clear()
        _hists.clear()


# Log messages carry details (ids, times) after a colon or comma: keep only the first words, so
# "failed to generate LLM completion: Request timed out." becomes one series, not thousands.
_EVENT_CUT = re.compile(r"[:,(\[{]")


class LogCounter(logging.Handler):
    """Counts every WARNING and ERROR by logger and event (Grafana: "what goes wrong most")."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        try:
            msg = record.msg
            event = msg.get("event", "") if isinstance(msg, dict) else record.getMessage()
            event = _EVENT_CUT.split(str(event), maxsplit=1)[0].strip()[:60] or "?"
            inc(
                "log_events_total",
                level=record.levelname.lower(),
                logger=record.name.split(".")[0]
                if record.name.startswith("livekit")
                else record.name,
                event=event,
            )
        except Exception:  # metrics must never break logging
            pass
