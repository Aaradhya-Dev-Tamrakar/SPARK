#!/usr/bin/env python3
"""
test_sil_emulator.py

Unit and integration tests for tools/sil_wearable_emulator.py.
Covers synthetic streaming, Layer 1 gate filtering, deterministic mock
classifier, Wire Format v1 output, fault injection modes, HTML/PDF dossier
generation, and HTTP replay against gateway/server.py.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import pytest

from gateway.receiver.wire_format import parse_event
from gateway.server import create_server
from tools.sil_wearable_emulator import (
    UINT32_MAX,
    DeterministicMockClassifier,
    SilThresholdGate,
    build_wire_payload,
    extract_peak_features,
    main,
    run_sil_emulation,
)


def test_sil_gate_threshold_and_clock_wrap() -> None:
    gate = SilThresholdGate(threshold_g=2.5, queue_timeout_ms=10_000)
    assert not gate.evaluate(0.0, 0.0, 1.0, UINT32_MAX - 50)
    assert gate.evaluate(3.0, 0.0, 0.0, UINT32_MAX - 10)
    assert gate.queued
    # Wrapped timestamp 50 ms later is still within 10 s timeout
    assert not gate.evaluate(0.0, 0.0, 1.0, 40)
    assert gate.queued
    # 10,050 ms after trigger expires the queue
    assert not gate.evaluate(0.0, 0.0, 1.0, 10_050)
    assert not gate.queued


def test_peak_features_and_wire_v1_roundtrip() -> None:
    samples = np.zeros((200, 6), dtype=np.float32)
    samples[50, 0] = -3.4
    samples[60, 2] = 5.1
    samples[70, 4] = -180.5

    peaks = extract_peak_features(samples)
    assert peaks["a_x"] == pytest.approx(-3.4, abs=1e-3)
    assert peaks["a_z"] == pytest.approx(5.1, abs=1e-3)
    assert peaks["w_y"] == pytest.approx(-180.5, abs=1e-3)

    raw = build_wire_payload(
        event_id="SIL-TEST-01",
        device_id="SPARK-SIL-01",
        timestamp_ms=UINT32_MAX + 123,
        confidence=0.91,
        peak_features=peaks,
    )
    event = parse_event(raw)
    assert event.event_id == "SIL-TEST-01"
    assert event.timestamp_ms == 122
    assert event.confidence == pytest.approx(0.91)
    assert event.peak_features["a_z"] == pytest.approx(5.1, abs=1e-3)


def test_mock_classifier_separates_fall_and_adl() -> None:
    clf = DeterministicMockClassifier()
    fall = np.zeros((200, 6), dtype=np.float32)
    fall[100, 2] = 5.5
    fall[100, 4] = 220.0

    adl = np.zeros((200, 6), dtype=np.float32)
    adl[:, 2] = 1.1

    assert clf.predict_fall_prob(fall) > 0.8
    assert clf.predict_fall_prob(adl) < 0.2


def test_sil_emulation_synthetic_in_process_creates_dossiers(tmp_path: Path) -> None:
    out_dir = tmp_path / "sil_out"
    summary = run_sil_emulation(
        source="synthetic",
        force_mock=True,
        out_dir=out_dir,
        seed=42,
    )
    assert summary.evidence_status == "locally checked"
    assert summary.source_mode == "synthetic"
    assert summary.inference_backend == "deterministic_mock"
    assert summary.trials_streamed == 5
    assert summary.layer1_triggered == 3
    assert summary.layer1_filtered == 2
    assert summary.layer2_confirmed == 3
    assert summary.gateway_ingested == 3
    assert summary.gateway_errors == 0

    for eid in summary.event_ids:
        assert (out_dir / f"{eid}.json").is_file()
        assert (out_dir / f"SPARK_Report_{eid}.pdf").is_file()
        assert (out_dir / f"SPARK_Report_{eid}.html").is_file()


def test_sil_emulation_fault_injection_flags(tmp_path: Path) -> None:
    out_dir = tmp_path / "sil_faults"
    summary = run_sil_emulation(
        source="synthetic",
        force_mock=True,
        out_dir=out_dir,
        drop_rate=1.0,
        corrupt_json=True,
        burst_adl=True,
        clock_wrap=True,
        seed=7,
    )
    assert summary.trials_streamed == 25
    assert summary.layer1_filtered >= 20
    assert summary.wire_packets_generated >= 3
    assert summary.wire_packets_dropped == summary.wire_packets_generated
    assert summary.gateway_ingested == 0
    assert summary.corrupt_frames_injected == 3
    assert summary.corrupt_frames_rejected == 3
    assert summary.clock_wrap_events >= 1
    assert summary.gateway_errors == 0


def test_sil_emulation_invalid_drop_rate(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="drop_rate"):
        run_sil_emulation(source="synthetic", out_dir=tmp_path, drop_rate=1.5)


def test_sil_emulation_http_replay_against_gateway_server(tmp_path: Path) -> None:
    store_dir = tmp_path / "server_events"
    server = create_server(
        host="127.0.0.1",
        port=0,
        store_dir=store_dir,
        enable_demo_replay=True,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        summary_path = tmp_path / "summary.json"
        rc = main(
            [
                "--source",
                "synthetic",
                "--mock-model",
                "--corrupt-json",
                "--clock-wrap",
                "--gateway-url",
                base_url,
                "--out-dir",
                str(tmp_path / "unused"),
                "--summary-json",
                str(summary_path),
            ]
        )
        assert rc == 0
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        assert payload["gateway_ingested"] == 3
        assert payload["corrupt_frames_rejected"] == 3
        assert payload["gateway_errors"] == 0
        assert payload["clock_wrap_events"] >= 1
    finally:
        server.shutdown()
        server.server_close()
