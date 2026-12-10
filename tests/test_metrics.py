"""The /metrics endpoint that Prometheus reads for Grafana."""

import logging

from fastapi.testclient import TestClient

from app.core import metrics


def setup_function() -> None:
    metrics.reset()


def test_counters_and_histograms_use_the_prometheus_text_format() -> None:
    metrics.inc("bookings_total", ok="true")
    metrics.inc("bookings_total", ok="true")
    metrics.observe("hms_request_seconds", 0.7, method="GET", path="/users")
    text = metrics.render()
    assert 'bookings_total{ok="true"} 2' in text
    assert "# TYPE hms_request_seconds histogram" in text
    # Cumulative buckets: 0.7 s is in le=1 and above, not in le=0.5.
    assert 'hms_request_seconds_bucket{method="GET",path="/users",le="0.5"} 0' in text
    assert 'hms_request_seconds_bucket{method="GET",path="/users",le="1"} 1' in text
    assert 'hms_request_seconds_bucket{method="GET",path="/users",le="+Inf"} 1' in text
    assert 'hms_request_seconds_count{method="GET",path="/users"} 1' in text


def test_warnings_are_counted_by_their_first_words() -> None:
    handler = metrics.LogCounter()
    record = logging.LogRecord(
        "livekit.agents", logging.WARNING, "x", 1,
        "failed to generate LLM completion: Request timed out., retrying in 0.1s", None, None,
    )  # fmt: skip
    handler.handle(record)
    handler.handle(logging.LogRecord("app.x", logging.INFO, "x", 1, "fine", None, None))
    text = metrics.render()
    assert (
        'log_events_total{event="failed to generate LLM completion",level="warning",'
        'logger="livekit"} 1'
    ) in text
    assert "fine" not in text


def test_metrics_are_served_locally_but_not_through_the_public_tunnel() -> None:
    from app.main import app

    with TestClient(app) as client:
        client.get("/health")
        local = client.get("/metrics")
        assert local.status_code == 200
        public = client.get("/metrics", headers={"X-Forwarded-For": "1.2.3.4"})
        assert public.status_code == 404
