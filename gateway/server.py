#!/usr/bin/env python3
"""
server.py

SPARK Gateway Local REST & Dashboard Server.
Provides local network endpoints to serve incident records and clinical PDF
reports to the web/mobile display client (Layer 3), per SPARK_TRACKER.md §2.1.

Endpoints:
  - GET /                   : Embedded responsive web dashboard
  - GET /api/health         : Service health check
  - GET /api/schema         : Machine-readable Gateway API v1 contract (JSON)
  - GET /api/events         : List recent fall event records (JSON)
  - GET /api/events/<id>    : Retrieve specific event details (JSON)
  - GET /api/reports/<id>   : Download/view clinical PDF or HTML report
  - GET /api/stream         : Server-Sent Events (SSE) live incident push
  - POST /api/replay        : Gated Wire Format v1 ingest (--enable-demo-replay)
"""

from __future__ import annotations

import argparse
import json
import logging
import queue
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from gateway.main import handle_event
from gateway.receiver.wire_format import WireFormatError, parse_event
from gateway.shap_pipeline.explainer import ShapExplainer, get_explainer
from gateway.storage.json_store import JsonEventStore

logger = logging.getLogger("spark.gateway.server")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "docs" / "GATEWAY_API_v1.json"
MAX_REPLAY_BODY_BYTES = 65_536
SAFE_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SSE_KEEPALIVE_S = 15.0


def _parse_cors_origins(raw: str | list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Normalize CORS origin configuration into a tuple of allowed origin strings."""
    if raw is None:
        return ("*",)
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
        return tuple(items) if items else ("*",)
    items = [str(part).strip() for part in raw if str(part).strip()]
    return tuple(items) if items else ("*",)


def _is_safe_event_id(event_id: str) -> bool:
    """Reject empty IDs or path traversal tokens in route parameters."""
    if not event_id or ".." in event_id:
        return False
    return bool(SAFE_EVENT_ID_RE.match(event_id))


class EventBroadcaster:
    """Thread-safe fan-out broadcaster for Server-Sent Events (SSE) subscribers."""

    def __init__(self, max_queue_size: int = 64) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[queue.Queue[dict[str, Any] | None]] = []
        self._max_queue_size = max_queue_size

    def subscribe(self) -> queue.Queue[dict[str, Any] | None]:
        sub: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=self._max_queue_size)
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: queue.Queue[dict[str, Any] | None]) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    def publish(self, event_type: str, data: dict[str, Any], event_id: str | None = None) -> None:
        message = {"event": event_type, "data": data, "id": event_id}
        with self._lock:
            subscribers = list(self._subscribers)
        for sub in subscribers:
            try:
                sub.put_nowait(message)
            except queue.Full:
                try:
                    sub.get_nowait()
                    sub.put_nowait(message)
                except (queue.Empty, queue.Full):
                    pass

    def close_all(self) -> None:
        """Signal all active SSE subscribers to terminate cleanly."""
        with self._lock:
            subscribers = list(self._subscribers)
            self._subscribers.clear()
        for sub in subscribers:
            try:
                sub.put_nowait(None)
            except queue.Full:
                pass

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SPARK Fall Detection Gateway</title>
    <style>
        :root {
            --bg-color: #0f172a;
            --card-bg: #1e293b;
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --accent-red: #ef4444;
            --accent-green: #22c55e;
            --accent-blue: #3b82f6;
            --border-color: #334155;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-primary);
            margin: 0;
            padding: 24px;
        }
        .container {
            max-width: 960px;
            margin: 0 auto;
        }
        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 16px;
            margin-bottom: 24px;
        }
        h1 { margin: 0; font-size: 24px; display: flex; align-items: center; gap: 8px; }
        .badge-live {
            background-color: rgba(34, 197, 94, 0.2);
            color: var(--accent-green);
            font-size: 12px;
            padding: 4px 8px;
            border-radius: 9999px;
            border: 1px solid var(--accent-green);
        }
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }
        .stat-card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
        }
        .stat-label { color: var(--text-secondary); font-size: 13px; margin-bottom: 4px; }
        .stat-value { font-size: 24px; font-weight: bold; }
        .event-card {
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 18px;
            margin-bottom: 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .event-title { font-size: 16px; font-weight: bold; margin-bottom: 4px; }
        .event-meta { font-size: 13px; color: var(--text-secondary); }
        .btn-pdf {
            background-color: var(--accent-blue);
            color: white;
            padding: 8px 16px;
            border-radius: 6px;
            text-decoration: none;
            font-size: 13px;
            font-weight: 500;
        }
        .btn-pdf:hover { opacity: 0.9; }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>⚡ SPARK Clinical Gateway <span class="badge-live">● SYSTEM ACTIVE</span></h1>
            <div>Layer 3 Local Display</div>
        </header>

        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-label">Total Fall Incidents</div>
                <div class="stat-value" id="stat-total">--</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Latest Node Confirmed</div>
                <div class="stat-value" id="stat-latest-node">--</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Explainability Engine</div>
                <div class="stat-value" style="color: var(--accent-green)">Active (SHAP)</div>
            </div>
        </div>

        <h2>Recent Fall Incidents</h2>
        <div id="events-list">Loading telemetry stream...</div>
    </div>

    <script>
        async function fetchEvents() {
            try {
                const res = await fetch('/api/events');
                const data = await res.json();
                document.getElementById('stat-total').innerText = data.length;
                if (data.length > 0) {
                    document.getElementById('stat-latest-node').innerText = data[0].device_id || 'SPARK-NODE-01';
                }
                const container = document.getElementById('events-list');
                if (data.length === 0) {
                    container.innerHTML = '<p style="color: var(--text-secondary)">No fall incidents recorded yet.</p>';
                    return;
                }
                container.innerHTML = data.map(ev => `
                    <div class="event-card">
                        <div>
                            <div class="event-title">🚨 Confirmed Fall Event #${ev.event_id}</div>
                            <div class="event-meta">
                                Device: <strong>${ev.device_id}</strong> &nbsp;|&nbsp;
                                Confidence: <strong>${(ev.confidence * 100).toFixed(1)}%</strong> &nbsp;|&nbsp;
                                Primary Trigger: <strong>${ev.shap_top_feature || 'a_z'}</strong>
                            </div>
                        </div>
                        <a class="btn-pdf" href="/api/reports/${ev.event_id}" target="_blank">📄 View Clinical PDF</a>
                    </div>
                `).join('');
            } catch (err) {
                document.getElementById('events-list').innerText = 'Failed to connect to gateway API: ' + err;
            }
        }
        fetchEvents();
        setInterval(fetchEvents, 3000);
    </script>
</body>
</html>
"""


class GatewayRequestHandler(BaseHTTPRequestHandler):
    store: JsonEventStore
    store_dir: Path
    cors_origins: tuple[str, ...] = ("*",)
    enable_demo_replay: bool = False
    schema_path: Path = DEFAULT_SCHEMA_PATH
    broadcaster: EventBroadcaster
    explainer: ShapExplainer

    def _resolve_cors_origin(self) -> str | None:
        if "*" in self.cors_origins:
            return "*"
        request_origin = self.headers.get("Origin")
        if request_origin and request_origin in self.cors_origins:
            return request_origin
        return None

    def _set_cors_headers(self) -> None:
        allowed_origin = self._resolve_cors_origin()
        if allowed_origin is not None:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            if allowed_origin != "*":
                self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept, Last-Event-ID")
        self.send_header("Access-Control-Max-Age", "600")

    def _send_json(self, status: int, data: Any) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self._set_cors_headers()
        self.end_headers()
        self.wfile.write(payload)

    def _send_sse_frame(
        self,
        event_type: str,
        data: dict[str, Any],
        event_id: str | None = None,
    ) -> None:
        lines: list[str] = []
        if event_id:
            lines.append(f"id: {event_id}")
        lines.append(f"event: {event_type}")
        lines.append(f"data: {json.dumps(data)}")
        payload = ("\n".join(lines) + "\n\n").encode("utf-8")
        self.wfile.write(payload)
        self.wfile.flush()

    def _handle_sse_stream(self, query: dict[str, list[str]]) -> None:
        once_raw = (query.get("once", [""])[0] or "").strip().lower()
        once = once_raw in {"1", "true", "yes"}
        max_events: int | None = None
        if "max_events" in query:
            try:
                max_events = max(0, int(query["max_events"][0]))
            except (TypeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "max_events must be an integer"})
                return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        is_finite = once or max_events is not None
        self.send_header("Connection", "close" if is_finite else "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self._set_cors_headers()
        self.end_headers()
        self.close_connection = True

        sub = self.broadcaster.subscribe()
        sent_incidents = 0
        try:
            self._send_sse_frame(
                "connected",
                {
                    "status": "connected",
                    "service": "spark-gateway-api",
                    "timestamp_ms": int(time.time() * 1000),
                },
            )
            if once or (max_events is not None and sent_incidents >= max_events):
                return

            while True:
                try:
                    msg = sub.get(timeout=SSE_KEEPALIVE_S)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue

                if msg is None:
                    return

                self._send_sse_frame(
                    event_type=str(msg.get("event", "message")),
                    data=msg.get("data", {}),
                    event_id=msg.get("id"),
                )
                if msg.get("event") == "incident":
                    sent_incidents += 1
                    if max_events is not None and sent_incidents >= max_events:
                        return
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            logger.debug("SSE client disconnected: %s", self.address_string())
        finally:
            self.broadcaster.unsubscribe(sub)

    def _load_schema_document(self) -> dict[str, Any]:
        if self.schema_path.is_file():
            return json.loads(self.schema_path.read_text(encoding="utf-8"))
        return {
            "openapi": "3.1.0",
            "info": {"title": "SPARK Gateway API", "version": "1.0.0"},
            "x-spark-metadata": {"evidence_status": "locally checked"},
            "paths": {
                "/api/health": {"get": {"summary": "Service health check"}},
                "/api/schema": {"get": {"summary": "API contract JSON"}},
                "/api/events": {"get": {"summary": "List recent fall events"}},
                "/api/events/{event_id}": {"get": {"summary": "Get event detail"}},
                "/api/reports/{event_id}": {"get": {"summary": "Get clinical PDF report"}},
                "/api/reports/{event_id}.html": {"get": {"summary": "Get HTML report"}},
                "/api/stream": {"get": {"summary": "SSE live incident stream"}},
                "/api/replay": {"post": {"summary": "Gated Wire Format v1 ingest"}},
            },
        }

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._set_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        query = parse_qs(parsed.query)

        # 1. Web Dashboard Root
        if path == "" or path == "/":
            body = DASHBOARD_HTML_TEMPLATE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._set_cors_headers()
            self.end_headers()
            self.wfile.write(body)
            return

        # 2. API Health
        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "healthy",
                    "service": "spark-gateway-api",
                    "version": "1.0.0",
                    "demo_replay_enabled": self.enable_demo_replay,
                    "sse_subscribers": self.broadcaster.subscriber_count,
                },
            )
            return

        # 3. API Schema
        if path == "/api/schema":
            self._send_json(HTTPStatus.OK, self._load_schema_document())
            return

        # 4. API Live Incident Stream (SSE)
        if path == "/api/stream":
            self._handle_sse_stream(query)
            return

        # 5. API Events List
        if path == "/api/events":
            records = self.store.list_events()
            self._send_json(HTTPStatus.OK, records)
            return

        # 6. API Event Detail
        if path.startswith("/api/events/"):
            event_id = path.split("/api/events/", 1)[1].strip()
            if not _is_safe_event_id(event_id):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid event_id: {event_id}"})
                return
            record = self.store.load_event(event_id)
            if record:
                self._send_json(HTTPStatus.OK, record)
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Event {event_id} not found"})
            return

        # 7. API Report Download (PDF and HTML)
        if path.startswith("/api/reports/"):
            raw_id = path.split("/api/reports/", 1)[1].strip()
            wants_html = raw_id.endswith(".html") or raw_id.endswith("/html")
            event_id = raw_id.replace(".html", "").replace("/html", "").replace(".pdf", "")
            if not _is_safe_event_id(event_id):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid event_id: {event_id}"})
                return

            if wants_html:
                html_path = self.store_dir / f"SPARK_Report_{event_id}.html"
                if not html_path.is_file():
                    html_path = self.store_dir / f"{event_id}.html"
                if html_path.is_file():
                    html_bytes = html_path.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html_bytes)))
                    self._set_cors_headers()
                    self.end_headers()
                    self.wfile.write(html_bytes)
                    return
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": f"Report HTML for event {event_id} not found"},
                )
                return

            # Default: PDF file matching pattern
            pdf_path = self.store_dir / f"SPARK_Report_{event_id}.pdf"
            if not pdf_path.is_file():
                pdf_path = self.store_dir / f"{event_id}.pdf"

            if pdf_path.is_file():
                pdf_bytes = pdf_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header(
                    "Content-Disposition", f'inline; filename="SPARK_Report_{event_id}.pdf"'
                )
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self._set_cors_headers()
                self.end_headers()
                self.wfile.write(pdf_bytes)
            else:
                self._send_json(
                    HTTPStatus.NOT_FOUND, {"error": f"Report PDF for event {event_id} not found"}
                )
            return

        # Not Found
        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint {path} not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path != "/api/replay":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint {path} not found"})
            return

        if not self.enable_demo_replay:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "error": (
                        "POST /api/replay is disabled. Restart gateway/server.py "
                        "with --enable-demo-replay to accept simulated Wire Format v1 events."
                    )
                },
            )
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header"})
            return

        if content_length <= 0:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body must not be empty"})
            return
        if content_length > MAX_REPLAY_BODY_BYTES:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": f"Request body exceeds limit of {MAX_REPLAY_BODY_BYTES} bytes"},
            )
            return

        raw_body = self.rfile.read(content_length)
        try:
            event = parse_event(raw_body)
        except (WireFormatError, ValueError, TypeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if not _is_safe_event_id(event.event_id):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": f"Invalid event_id: {event.event_id}"}
            )
            return

        handle_event(event, self.store, self.explainer, self.store_dir)
        saved = self.store.load_event(event.event_id) or {}
        shap_info = saved.get("shap") or {}
        summary = {
            "status": "ingested",
            "event_id": event.event_id,
            "device_id": event.device_id,
            "timestamp_ms": event.timestamp_ms,
            "confidence": event.confidence,
            "shap_top_feature": shap_info.get("top_feature"),
            "pdf_url": f"/api/reports/{event.event_id}",
            "html_url": f"/api/reports/{event.event_id}.html",
        }
        self.broadcaster.publish("incident", summary, event_id=event.event_id)
        self._send_json(HTTPStatus.CREATED, summary)

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug(
            "%s - - [%s] %s", self.address_string(), self.log_date_time_string(), format % args
        )


class SparkGatewayServer(ThreadingHTTPServer):
    """ThreadingHTTPServer subclass with broadcaster lifecycle cleanup."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[BaseHTTPRequestHandler]):
        self.broadcaster = EventBroadcaster()
        super().__init__(server_address, handler_cls)

    def server_close(self) -> None:
        self.broadcaster.close_all()
        super().server_close()


def create_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    store_dir: Path = Path("data/gateway_events"),
    cors_origins: str | list[str] | tuple[str, ...] | None = "*",
    enable_demo_replay: bool = False,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
    explainer: ShapExplainer | None = None,
) -> SparkGatewayServer:
    """Create a configured ThreadingHTTPServer instance for the SPARK gateway API."""
    store_dir.mkdir(parents=True, exist_ok=True)
    store = JsonEventStore(store_dir=store_dir)
    parsed_origins = _parse_cors_origins(cors_origins)
    active_explainer = explainer if explainer is not None else get_explainer()

    class CustomHandler(GatewayRequestHandler):
        pass

    CustomHandler.store = store
    CustomHandler.store_dir = store_dir
    CustomHandler.cors_origins = parsed_origins
    CustomHandler.enable_demo_replay = enable_demo_replay
    CustomHandler.schema_path = schema_path
    CustomHandler.explainer = active_explainer

    server = SparkGatewayServer((host, port), CustomHandler)
    CustomHandler.broadcaster = server.broadcaster
    logger.info(
        "SPARK Gateway Server configured at http://%s:%d (cors=%s, demo_replay=%s)",
        host,
        port,
        ",".join(parsed_origins),
        enable_demo_replay,
    )
    return server


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    parser = argparse.ArgumentParser(description="SPARK Gateway REST API & Dashboard Server")
    parser.add_argument("--host", default="0.0.0.0", help="Binding host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8000, help="Port number (default: 8000)")
    parser.add_argument(
        "--store-dir",
        type=Path,
        default=Path("data/gateway_events"),
        help="Incident storage directory",
    )
    parser.add_argument(
        "--cors-origins",
        default="*",
        help="Comma-separated allowed CORS origins for LAN clients (default: *)",
    )
    parser.add_argument(
        "--enable-demo-replay",
        action="store_true",
        help="Enable POST /api/replay to ingest simulated Wire Format v1 events",
    )
    parser.add_argument(
        "--schema-path",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="Path to Gateway API v1 schema JSON (default: docs/GATEWAY_API_v1.json)",
    )
    args = parser.parse_args()

    server = create_server(
        host=args.host,
        port=args.port,
        store_dir=args.store_dir,
        cors_origins=args.cors_origins,
        enable_demo_replay=args.enable_demo_replay,
        schema_path=args.schema_path,
    )
    print(f"SPARK Gateway API & Dashboard running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
