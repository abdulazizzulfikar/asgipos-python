"""README "Observability": /health, /ready, /metrics, X-Request-ID."""

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


def test_health_and_ready(api):
    client = Client()
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_request_id_is_generated_and_echoed(api):
    client = Client()
    resp = client.get("/health")
    assert resp.headers["X-Request-ID"]


def test_request_id_passthrough(api):
    client = Client()
    resp = client.get("/health", headers={"X-Request-ID": "fixed-id-123"})
    assert resp.headers["X-Request-ID"] == "fixed-id-123"


def test_metrics_served_from_loopback_without_token():
    client = Client()
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert b"http_requests_total" in resp.content


def test_metrics_refused_when_a_proxy_header_is_present():
    """No METRICS_TOKEN configured in tests, so a request claiming to come
    through a proxy (X-Forwarded-For) must be refused, not trusted —
    README: "any request carrying proxy headers gets 404".
    """
    client = Client()
    resp = client.get("/metrics", headers={"X-Forwarded-For": "1.2.3.4"})
    assert resp.status_code == 404


def test_request_log_carries_business_id_for_an_authenticated_request(api, business, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="apps.core.request"):
        resp = api.get("/v1/me")
    assert resp.status_code == 200

    records = [r for r in caplog.records if r.name == "apps.core.request"]
    assert records, "expected a 'request' log line from RequestIDMiddleware"
    assert records[-1].business_id is not None
