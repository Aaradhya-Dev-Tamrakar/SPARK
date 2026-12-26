#!/usr/bin/env python3
"""
test_gateway_server.py

Unit tests for SPARK Gateway REST & Dashboard Server (gateway/server.py).
"""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from gateway.receiver.wire_format import EventPayload
from gateway.server import create_server
from gateway.shap_pipeline.explainer import ShapAttribution
from gateway.storage.json_store import JsonEventStore


@pytest.fixture
def server_fixture(tmp_path: Path):
    store_dir = tmp_path / "events"
    store_dir.mkdir(parents=True, exist_ok=True)
    store = JsonEventStore(store_dir=store_dir)

    # Seed one test event
    event = EventPayload(
        event_id="TEST001",
        device_id="SPARK-NODE-01",
        firmware_version="v1.0.0-s3",
        timestamp_ms=1700000000000,
        confidence=0.92,
        peak_features={"a_x": 0.4, "a_y": 0.6, "a_z": 3.8, "w_x": 0.8, "w_y": 1.4, "w_z": 0.7},
    )
    shap_res = ShapAttribution(
        values={"a_z": 0.48, "w_y": 0.22},
        top_feature="a_z",
        clinical_summary="High vertical impact detected.",
    )
    # Create dummy pdf and html
    pdf_path = store_dir / "SPARK_Report_TEST001.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 dummy report content")
    html_path = store_dir / "SPARK_Report_TEST001.html"
    html_path.write_text(
        "<!DOCTYPE html><html><body>SPARK Report HTML</body></html>", encoding="utf-8"
    )

    store.save_event("TEST001", event, shap_res, str(pdf_path))

    # Start server on ephemeral port (127.0.0.1:0 lets OS assign port)
    server = create_server(host="127.0.0.1", port=0, store_dir=store_dir)
    port = server.server_address[1]

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    yield base_url

    server.shutdown()
    server.server_close()


def test_server_dashboard_root(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/") as response:
        assert response.status == 200
        html = response.read().decode("utf-8")
        assert "SPARK Fall Detection Gateway" in html
        assert "Recent Fall Incidents" in html


def test_server_health_check(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/health") as response:
        assert response.status == 200
        data = json.loads(response.read().decode("utf-8"))
        assert data["status"] == "healthy"
        assert data["service"] == "spark-gateway-api"


def test_server_list_events(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/events") as response:
        assert response.status == 200
        events = json.loads(response.read().decode("utf-8"))
        assert len(events) == 1
        assert events[0]["event_id"] == "TEST001"
        assert events[0]["confidence"] == 0.92


def test_server_get_event_detail(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/events/TEST001") as response:
        assert response.status == 200
        data = json.loads(response.read().decode("utf-8"))
        assert data["event_id"] == "TEST001"
        assert data["shap"]["top_feature"] == "a_z"


def test_server_get_event_not_found(server_fixture: str):
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(f"{server_fixture}/api/events/NONEXISTENT")
    assert exc_info.value.code == 404


def test_server_get_pdf_report(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/reports/TEST001") as response:
        assert response.status == 200
        assert response.headers.get("Content-Type") == "application/pdf"
        body = response.read()
        assert body.startswith(b"%PDF-1.4")


def test_server_get_pdf_report_not_found(server_fixture: str):
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(f"{server_fixture}/api/reports/MISSING")
    assert exc_info.value.code == 404


def test_server_get_html_report(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/reports/TEST001.html") as response:
        assert response.status == 200
        assert "text/html" in response.headers.get("Content-Type")
        body = response.read().decode("utf-8")
        assert "<!DOCTYPE html>" in body
        assert "SPARK Report HTML" in body


def test_server_get_schema(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/schema") as response:
        assert response.status == 200
        schema = json.loads(response.read().decode("utf-8"))
        assert schema["openapi"] == "3.1.0"
        assert "/api/stream" in schema["paths"]
        assert "/api/replay" in schema["paths"]
        assert schema["x-spark-metadata"]["evidence_status"] == "locally checked"


def test_server_replay_disabled_by_default(server_fixture: str):
    payload = json.dumps(
        {
            "event_id": "REPLAY001",
            "device_id": "SPARK-SIL-01",
            "firmware_version": "v1.0.0-sil",
            "timestamp_ms": 1700000001000,
            "confidence": 0.91,
            "peak_features": {
                "a_x": 0.5,
                "a_y": 0.4,
                "a_z": 4.2,
                "w_x": 20.0,
                "w_y": 80.0,
                "w_z": 15.0,
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{server_fixture}/api/replay",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req)
    assert exc_info.value.code == 403


def test_server_sse_once_endpoint(server_fixture: str):
    with urllib.request.urlopen(f"{server_fixture}/api/stream?once=1", timeout=5) as response:
        assert response.status == 200
        assert "text/event-stream" in response.headers.get("Content-Type", "")
        body = response.read().decode("utf-8")
        assert "event: connected" in body
        assert '"status": "connected"' in body


def test_server_path_traversal_rejected(server_fixture: str):
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(f"{server_fixture}/api/events/..secret")
    assert exc_info.value.code == 400


def test_server_cors_allowlist_and_preflight(tmp_path: Path):
    allowed = "http://192.168.1.42:5173"
    server = create_server(
        host="127.0.0.1",
        port=0,
        store_dir=tmp_path / "cors_events",
        cors_origins=f"http://localhost:3000,{allowed}",
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    try:
        # Allowed origin reflected with Vary: Origin
        req_ok = urllib.request.Request(
            f"{base_url}/api/health",
            headers={"Origin": allowed},
            method="OPTIONS",
        )
        with urllib.request.urlopen(req_ok) as resp:
            assert resp.status == 204
            assert resp.headers.get("Access-Control-Allow-Origin") == allowed
            assert resp.headers.get("Vary") == "Origin"
            assert "POST" in resp.headers.get("Access-Control-Allow-Methods", "")

        # Disallowed origin does not get Access-Control-Allow-Origin
        req_bad = urllib.request.Request(
            f"{base_url}/api/health",
            headers={"Origin": "http://evil.example"},
            method="GET",
        )
        with urllib.request.urlopen(req_bad) as resp:
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") is None
    finally:
        server.shutdown()
        server.server_close()


def test_server_replay_and_sse_live_push(tmp_path: Path):
    store_dir = tmp_path / "replay_events"
    server = create_server(
        host="127.0.0.1",
        port=0,
        store_dir=store_dir,
        enable_demo_replay=True,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    sse_chunks: list[str] = []
    sse_ready = threading.Event()

    def _listen_sse() -> None:
        with urllib.request.urlopen(f"{base_url}/api/stream?max_events=1", timeout=5) as resp:
            sse_ready.set()
            sse_chunks.append(resp.read().decode("utf-8"))

    sse_thread = threading.Thread(target=_listen_sse, daemon=True)
    sse_thread.start()
    assert sse_ready.wait(timeout=2.0)
    import time

    deadline = time.monotonic() + 2.0
    while server.broadcaster.subscriber_count < 1 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert server.broadcaster.subscriber_count >= 1

    try:
        # Reject corrupt JSON with 400
        bad_req = urllib.request.Request(
            f"{base_url}/api/replay",
            data=b"{bad-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as bad_exc:
            urllib.request.urlopen(bad_req)
        assert bad_exc.value.code == 400

        # Reject oversized body with 413
        big_req = urllib.request.Request(
            f"{base_url}/api/replay",
            data=b"x" * 70_000,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as big_exc:
            urllib.request.urlopen(big_req)
        assert big_exc.value.code == 413

        # Valid Wire Format v1 payload returns 201 and pushes SSE incident
        good_payload = json.dumps(
            {
                "event_id": "LIVE001",
                "device_id": "SPARK-SIL-LIVE",
                "firmware_version": "v1.0.0-sil",
                "timestamp_ms": 1700000005000,
                "confidence": 0.95,
                "peak_features": {
                    "a_x": 0.8,
                    "a_y": 0.6,
                    "a_z": 4.9,
                    "w_x": 25.0,
                    "w_y": 110.0,
                    "w_z": 20.0,
                },
            }
        ).encode("utf-8")
        good_req = urllib.request.Request(
            f"{base_url}/api/replay",
            data=good_payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(good_req) as resp:
            assert resp.status == 201
            body = json.loads(resp.read().decode("utf-8"))
            assert body["status"] == "ingested"
            assert body["event_id"] == "LIVE001"
            assert body["pdf_url"] == "/api/reports/LIVE001"

        sse_thread.join(timeout=3.0)
        combined = "".join(sse_chunks)
        assert "event: connected" in combined
        assert "event: incident" in combined
        assert "id: LIVE001" in combined
        assert '"event_id": "LIVE001"' in combined
    finally:
        server.shutdown()
        server.server_close()
