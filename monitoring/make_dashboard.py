# ruff: noqa: E501, E741
"""Writes monitoring/grafana/dashboards/kodera.json. Edit here, run it, commit both:
    python monitoring/make_dashboard.py
"""

import json
from pathlib import Path

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
panels: list[dict] = []
y = 0


def row(title: str) -> None:
    global y
    panels.append({"type": "row", "title": title, "collapsed": False,
                   "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}})
    y += 1


def add(panel: dict, w: int, h: int, x: int) -> None:
    panel["id"] = len(panels) + 1
    panel["gridPos"] = {"h": h, "w": w, "x": x, "y": y}
    panels.append(panel)


def stat(title, expr, x, w=4, unit="short", desc="", thresholds=None):
    steps = thresholds or [{"color": "green", "value": None}]
    add({"type": "stat", "title": title, "description": desc, "datasource": PROM,
         "targets": [{"expr": expr, "refId": "A", "instant": True}],
         "fieldConfig": {"defaults": {"unit": unit, "decimals": 1 if unit == "s" else 0,
                                      "thresholds": {"mode": "absolute", "steps": steps}},
                         "overrides": []},
         "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                     "graphMode": "none", "textMode": "value"}}, w, 4, x)


def ts(title, targets, x, w=12, h=8, unit="short", desc=""):
    add({"type": "timeseries", "title": title, "description": desc, "datasource": PROM,
         "targets": [{"expr": e, "legendFormat": l, "refId": chr(65 + i)}
                     for i, (e, l) in enumerate(targets)],
         "fieldConfig": {"defaults": {"unit": unit, "custom": {"lineWidth": 2, "fillOpacity": 8,
                                                              "showPoints": "never"}},
                         "overrides": []},
         "options": {"legend": {"displayMode": "table", "placement": "bottom",
                                "calcs": ["mean", "max", "lastNotNull"]},
                     "tooltip": {"mode": "multi"}}}, w, h, x)


def logs(title, expr, x, w=24, h=10):
    add({"type": "logs", "title": title, "datasource": LOKI,
         "targets": [{"expr": expr, "refId": "A"}],
         "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                     "enableLogDetails": True, "prettifyLogMessage": False}}, w, h, x)


RED = [{"color": "green", "value": None}, {"color": "red", "value": 1}]
SLOW = [{"color": "green", "value": None}, {"color": "orange", "value": 2},
        {"color": "red", "value": 4}]

row("Now")
stat("Calls in progress", "sum(calls_active) or vector(0)", 0)
stat("Calls (24 h)", "sum(increase(calls_total[24h])) or vector(0)", 4)
stat("Bookings OK (24 h)", 'sum(increase(bookings_total{ok="true"}[24h])) or vector(0)', 8)
stat("Bookings failed (24 h)", 'sum(increase(bookings_total{ok="false"}[24h])) or vector(0)',
     12, thresholds=RED)
stat("Errors in logs (1 h)",
     'sum(increase(log_events_total{level=~"error|critical"}[1h])) or vector(0)', 16,
     thresholds=RED)
stat("Reply time p95 (1 h)",
     'histogram_quantile(0.95, sum by (le) (rate(voice_reply_seconds_bucket{stage="total"}[1h])))',
     20, unit="s", thresholds=SLOW,
     desc="From the moment the agent starts its reply until the reply is complete.")
y += 4

row("Phone calls: how fast the agent answers")
ts("Agent reply time (p50 / p95)", [
    ('histogram_quantile(0.5, sum by (le, kind) (rate(voice_reply_seconds_bucket{stage="total"}[5m])))', "p50 {{kind}}"),
    ('histogram_quantile(0.95, sum by (le, kind) (rate(voice_reply_seconds_bucket{stage="total"}[5m])))', "p95 {{kind}}"),
], 0, unit="s", desc="kind=tool: the reply looked something up (slots, booking). "
                     "kind=answer: a plain answer.")
ts("First sound to the caller (p95)", [
    ('histogram_quantile(0.95, sum by (le, kind) (rate(voice_reply_seconds_bucket{stage="first_voice"}[5m])))', "first voice {{kind}}"),
    ('histogram_quantile(0.95, sum by (le, kind) (rate(voice_reply_seconds_bucket{stage="model_first_output"}[5m])))', "model first output {{kind}}"),
], 12, unit="s", desc="How long the caller hears silence after the model starts.")
y += 8
ts("Calls by how they ended", [("sum by (reason) (increase(calls_total[1h]))", "{{reason}}")],
   0, unit="short")
ts("Bookings", [('sum by (ok) (increase(bookings_total[1h]))', "ok={{ok}}")], 12)
y += 8

row("Hospital software (Smart Hospital API)")
ts("Hospital API time p95 by endpoint", [
    ("histogram_quantile(0.95, sum by (le, method, path) (rate(hms_request_seconds_bucket[5m])))", "{{method}} {{path}}"),
], 0, unit="s", desc="Slow here = slow bookings. Free Render servers are slow and sleep.")
ts("Hospital API errors", [("sum by (path, error) (increase(hms_errors_total[5m]))", "{{path}} {{error}}")], 12)
y += 8

row("Call app API")
ts("Requests per second by route", [
    ("sum by (route, status) (rate(http_requests_total[5m]))", "{{route}} {{status}}")], 0, unit="reqps")
ts("Request time p95 by route", [
    ("histogram_quantile(0.95, sum by (le, route) (rate(http_request_seconds_bucket[5m])))", "{{route}}")], 12, unit="s")
y += 8

row("AI model (llama-server on the GPU)")
ts("Tokens per second", [
    ('avg(llamacpp:predicted_tokens_seconds)', "writing (answer)"),
    ('avg(llamacpp:prompt_tokens_seconds)', "reading (prompt)"),
], 0, w=8, desc="Writing speed limits every reply: a 70-token booking takes about 3 s at 23/s.")
ts("Busy / waiting requests", [
    ("sum(llamacpp:requests_processing)", "processing"),
    ("sum(llamacpp:requests_deferred)", "waiting (all slots busy)"),
], 8, w=8)
ts("Server CPU and memory", [
    ('100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])))', "CPU %"),
    ("100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)", "memory %"),
    ('100 * (1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})', "disk %"),
], 16, w=8, unit="percent")
y += 8

row("What goes wrong (warnings and errors)")
add({"type": "table", "title": "Top warnings / errors (last 24 h)", "datasource": PROM,
     "targets": [{"expr": "sort_desc(sum by (level, logger, event) (increase(log_events_total[24h])) > 0)",
                  "refId": "A", "instant": True, "format": "table"}],
     "transformations": [{"id": "organize", "options": {
         "excludeByName": {"Time": True},
         "renameByName": {"Value": "count", "event": "event", "logger": "where", "level": "level"}}}],
     "fieldConfig": {"defaults": {}, "overrides": []},
     "options": {"sortBy": [{"displayName": "count", "desc": True}]}}, 24, 8, 0)
y += 8
logs("Errors and warnings (all services)", '{level=~"error|warning|critical"}', 0)
y += 10
logs("Call app log", '{service="app"} != "GET /health" != "GET /metrics"', 0)
y += 10
logs("Model server log (AI model, speech-to-text, voice)", '{service="model-server"}', 0)
y += 10

dashboard = {
    "uid": "kodera", "title": "Kodera: calls, API and logs", "tags": ["kodera"],
    "timezone": "Asia/Kolkata", "refresh": "30s", "schemaVersion": 41,
    "time": {"from": "now-6h", "to": "now"}, "panels": panels, "editable": True,
}
out = Path(__file__).parent / "grafana" / "dashboards" / "kodera.json"
out.write_text(json.dumps(dashboard, indent=2) + "\n", encoding="utf-8")
print(f"wrote {out} ({len(panels)} panels)")
