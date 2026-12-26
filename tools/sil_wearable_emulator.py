#!/usr/bin/env python3
"""
sil_wearable_emulator.py

Hardware-free Software-in-the-Loop (SIL) wearable emulator for SPARK.
Streams held-out SisFall trials or deterministic synthetic scenarios through:
  Layer 1 ThresholdGate (|a| >= 2.5g, 10 s queue timeout)
    -> Layer 2 INT8 .tflite (or deterministic mock classifier in CI)
    -> Wire Format v1 JSON (docs/WIRE_FORMAT_v1.md)
    -> Gateway ingestion (in-process handle_event or HTTP POST /api/replay)
    -> HTML & PDF clinical incident dossier

All results emitted by this tool are labeled `locally checked` and do not
substitute for physical ESP32-S3 hardware, BLE radio, or wrist-wearable trials.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import random
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from gateway.main import handle_event
from gateway.receiver.wire_format import IMU_CHANNELS, WireFormatError, parse_event
from gateway.shap_pipeline.explainer import get_explainer
from gateway.storage.json_store import JsonEventStore

logger = logging.getLogger("spark.tools.sil_emulator")

MAGNITUDE_THRESHOLD_G = 2.5
QUEUE_TIMEOUT_MS = 10_000
WINDOW_SAMPLES = 200
SAMPLE_RATE_HZ = 100
SAMPLE_STEP_MS = 1000 // SAMPLE_RATE_HZ
UINT32_MAX = 0xFFFF_FFFF
DEFAULT_FALL_THRESHOLD = 0.5

# SisFall README constants: ADXL345 +/-16g 13-bit (256 LSB/g), ITG3200 +/-2000 dps 16-bit
SISFALL_ADXL345_COUNTS_PER_G = 256.0
SISFALL_ITG3200_DPS_PER_LSB = 4000.0 / 65536.0


@dataclass
class TrialWindow:
    """Single 6-axis IMU window in physical units (g, dps) at 100 Hz."""

    trial_id: str
    device_id: str
    label: str  # "fall" or "adl"
    source: str  # "synthetic" or "sisfall_waist"
    samples: np.ndarray  # shape (T, 6): a_x, a_y, a_z [g], w_x, w_y, w_z [dps]
    activity_code: str = "SYN"


@dataclass
class EmulatorSummary:
    """Structured run report for SIL wearable emulation."""

    evidence_status: str = "locally checked"
    source_mode: str = "synthetic"
    inference_backend: str = "deterministic_mock"
    trials_streamed: int = 0
    layer1_triggered: int = 0
    layer1_filtered: int = 0
    layer2_confirmed: int = 0
    wire_packets_generated: int = 0
    wire_packets_dropped: int = 0
    corrupt_frames_injected: int = 0
    corrupt_frames_rejected: int = 0
    clock_wrap_events: int = 0
    gateway_ingested: int = 0
    gateway_errors: int = 0
    event_ids: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_status": self.evidence_status,
            "source_mode": self.source_mode,
            "inference_backend": self.inference_backend,
            "trials_streamed": self.trials_streamed,
            "layer1_triggered": self.layer1_triggered,
            "layer1_filtered": self.layer1_filtered,
            "layer2_confirmed": self.layer2_confirmed,
            "wire_packets_generated": self.wire_packets_generated,
            "wire_packets_dropped": self.wire_packets_dropped,
            "corrupt_frames_injected": self.corrupt_frames_injected,
            "corrupt_frames_rejected": self.corrupt_frames_rejected,
            "clock_wrap_events": self.clock_wrap_events,
            "gateway_ingested": self.gateway_ingested,
            "gateway_errors": self.gateway_errors,
            "event_ids": self.event_ids,
            "artifacts": self.artifacts,
            "notes": self.notes,
        }


class SilThresholdGate:
    """Python mirror of firmware spark::layer1::ThresholdGate."""

    def __init__(
        self,
        threshold_g: float = MAGNITUDE_THRESHOLD_G,
        queue_timeout_ms: int = QUEUE_TIMEOUT_MS,
    ) -> None:
        self.threshold_g = threshold_g
        self.queue_timeout_ms = queue_timeout_ms
        self.queued = False
        self.last_peak_ms = 0

    def evaluate(self, ax: float, ay: float, az: float, timestamp_ms: int) -> bool:
        mag = math.sqrt(ax * ax + ay * ay + az * az)
        elapsed_ms = (timestamp_ms - self.last_peak_ms) & UINT32_MAX
        if self.queued and elapsed_ms > self.queue_timeout_ms:
            self.queued = False
        if mag >= self.threshold_g:
            self.last_peak_ms = timestamp_ms & UINT32_MAX
            self.queued = True
            return True
        return False

    def evaluate_window(self, samples: np.ndarray, start_ms: int) -> tuple[bool, int]:
        """Run the gate sample-by-sample across a window; return (triggered, trigger_ts_ms)."""
        triggered = False
        trigger_ts = start_ms & UINT32_MAX
        for idx in range(samples.shape[0]):
            ts_ms = (start_ms + idx * SAMPLE_STEP_MS) & UINT32_MAX
            if self.evaluate(
                float(samples[idx, 0]),
                float(samples[idx, 1]),
                float(samples[idx, 2]),
                ts_ms,
            ):
                if not triggered:
                    trigger_ts = ts_ms
                triggered = True
        return triggered, trigger_ts


def extract_peak_features(samples: np.ndarray) -> dict[str, float]:
    """Extract per-axis signed peak-magnitude values matching docs/WIRE_FORMAT_v1.md."""
    peaks: dict[str, float] = {}
    for ch_idx, ch_name in enumerate(IMU_CHANNELS):
        col = samples[:, ch_idx]
        peak_i = int(np.argmax(np.abs(col)))
        peaks[ch_name] = round(float(col[peak_i]), 4)
    return peaks


class DeterministicMockClassifier:
    """CI-safe deterministic fall classifier operating on physical IMU windows (g, dps)."""

    name = "deterministic_mock"

    def predict_fall_prob(self, samples: np.ndarray) -> float:
        accel_mag = np.linalg.norm(samples[:, :3], axis=1)
        gyro_mag = np.linalg.norm(samples[:, 3:6], axis=1)
        peak_a = float(np.max(accel_mag))
        peak_w = float(np.max(gyro_mag))
        # High impact acceleration + rotational velocity yields high P(FALL).
        score = 1.65 * (peak_a - 2.65) + 0.012 * (peak_w - 85.0)
        score = max(-20.0, min(20.0, score))
        return 1.0 / (1.0 + math.exp(-score))


class TfliteInt8Classifier:
    """INT8 .tflite wrapper used when TensorFlow/LiteRT runtime and model file exist."""

    name = "tflite_int8"

    def __init__(self, model_path: Path) -> None:
        try:
            import tensorflow as tf  # type: ignore[import-untyped]

            self._interpreter = tf.lite.Interpreter(model_path=str(model_path))
        except ImportError:
            from ai_edge_litert.interpreter import Interpreter  # type: ignore[import-not-found]

            self._interpreter = Interpreter(model_path=str(model_path))

        self._interpreter.allocate_tensors()
        self._input_details = self._interpreter.get_input_details()[0]
        self._output_details = self._interpreter.get_output_details()[0]

    def predict_fall_prob(self, samples: np.ndarray) -> float:
        inp = samples.astype(np.float32)
        expected_shape = tuple(self._input_details["shape"])
        if inp.ndim == 2:
            inp = np.expand_dims(inp, axis=0)
        if inp.shape != expected_shape:
            raise ValueError(f"Expected TFLite input shape {expected_shape}, got {inp.shape}")

        in_dtype = self._input_details["dtype"]
        scale, zero_point = self._input_details.get("quantization", (0.0, 0))
        if in_dtype == np.int8 and scale > 0:
            q_inp = np.clip(np.round(inp / scale + zero_point), -128, 127).astype(np.int8)
        else:
            q_inp = inp.astype(in_dtype)

        self._interpreter.set_tensor(self._input_details["index"], q_inp)
        self._interpreter.invoke()
        out = self._interpreter.get_tensor(self._output_details["index"])
        out_scale, out_zero = self._output_details.get("quantization", (0.0, 0))
        if self._output_details["dtype"] == np.int8 and out_scale > 0:
            out_f = (out.astype(np.float32) - out_zero) * out_scale
        else:
            out_f = out.astype(np.float32)

        flat = out_f.reshape(-1)
        if flat.size == 1:
            return float(np.clip(flat[0], 0.0, 1.0))
        return float(np.clip(flat[1], 0.0, 1.0))


def load_classifier(model_path: Path | None, force_mock: bool = False) -> Any:
    """Load TFLite INT8 model when available, otherwise deterministic CI mock."""
    if force_mock or model_path is None or not model_path.is_file():
        return DeterministicMockClassifier()
    try:
        return TfliteInt8Classifier(model_path)
    except Exception as exc:
        logger.warning("Falling back to deterministic mock classifier (%s)", exc)
        return DeterministicMockClassifier()


def _find_sisfall_dir(explicit: Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)
    repo_root = Path(__file__).resolve().parent.parent
    candidates.append(repo_root / "data" / "processed_sisfall")
    if repo_root.parent.name == ".worktrees":
        candidates.append(repo_root.parent.parent / "data" / "processed_sisfall")
    for cand in candidates:
        if (cand / "windows.npy").is_file() and (cand / "meta.csv").is_file():
            return cand
    return None


def _make_synthetic_window(
    rng: random.Random,
    peak_accel: tuple[float, float, float],
    peak_gyro: tuple[float, float, float],
    impact_idx: int = 100,
    noise_g: float = 0.06,
    noise_dps: float = 4.0,
) -> np.ndarray:
    samples = np.zeros((WINDOW_SAMPLES, 6), dtype=np.float32)
    samples[:, 2] = 1.0  # gravity baseline on z
    for t in range(WINDOW_SAMPLES):
        envelope = math.exp(-0.5 * ((t - impact_idx) / 5.5) ** 2)
        samples[t, 0] = peak_accel[0] * envelope + rng.gauss(0.0, noise_g)
        samples[t, 1] = peak_accel[1] * envelope + rng.gauss(0.0, noise_g)
        samples[t, 2] = 1.0 + (peak_accel[2] - 1.0) * envelope + rng.gauss(0.0, noise_g)
        samples[t, 3] = peak_gyro[0] * envelope + rng.gauss(0.0, noise_dps)
        samples[t, 4] = peak_gyro[1] * envelope + rng.gauss(0.0, noise_dps)
        samples[t, 5] = peak_gyro[2] * envelope + rng.gauss(0.0, noise_dps)
    return samples


def generate_synthetic_trials(seed: int = 42, burst_adl: bool = False) -> list[TrialWindow]:
    """Generate deterministic synthetic fall and ADL IMU windows for CI and SIL testing."""
    rng = random.Random(seed)
    trials = [
        TrialWindow(
            trial_id="SYN-F01-FWD",
            device_id="SPARK-SIL-01",
            label="fall",
            source="synthetic",
            activity_code="F01",
            samples=_make_synthetic_window(rng, (3.9, 0.7, 2.2), (45.0, 210.0, 35.0), 98),
        ),
        TrialWindow(
            trial_id="SYN-F05-LAT",
            device_id="SPARK-SIL-02",
            label="fall",
            source="synthetic",
            activity_code="F05",
            samples=_make_synthetic_window(rng, (0.9, 4.6, 2.1), (225.0, 55.0, 60.0), 104),
        ),
        TrialWindow(
            trial_id="SYN-F09-VERT",
            device_id="SPARK-SIL-03",
            label="fall",
            source="synthetic",
            activity_code="F09",
            samples=_make_synthetic_window(rng, (0.6, 0.8, 5.4), (95.0, 120.0, 40.0), 100),
        ),
        TrialWindow(
            trial_id="SYN-D01-WALK",
            device_id="SPARK-SIL-01",
            label="adl",
            source="synthetic",
            activity_code="D01",
            samples=_make_synthetic_window(rng, (0.35, 0.25, 1.35), (15.0, 18.0, 10.0), 95),
        ),
        TrialWindow(
            trial_id="SYN-D07-SIT",
            device_id="SPARK-SIL-02",
            label="adl",
            source="synthetic",
            activity_code="D07",
            samples=_make_synthetic_window(rng, (0.45, 0.30, 1.85), (28.0, 35.0, 14.0), 110),
        ),
    ]
    if burst_adl:
        for idx in range(20):
            # Mix sub-threshold walking bursts with a few near-threshold heel strikes.
            z_peak = 1.4 + (idx % 5) * 0.22
            trials.append(
                TrialWindow(
                    trial_id=f"SYN-BURST-D{idx:02d}",
                    device_id="SPARK-SIL-BURST",
                    label="adl",
                    source="synthetic",
                    activity_code="D01",
                    samples=_make_synthetic_window(
                        rng,
                        (0.4, 0.3, z_peak),
                        (18.0, 22.0, 12.0),
                        impact_idx=80 + (idx % 40),
                    ),
                )
            )
    return trials


def load_sisfall_trials(
    sisfall_dir: Path,
    max_trials: int = 12,
    burst_adl: bool = False,
) -> list[TrialWindow]:
    """Load held-out SisFall windows converted to physical units (g, dps)."""
    windows = np.load(sisfall_dir / "windows.npy", mmap_mode="r")
    with (sisfall_dir / "meta.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    trials: list[TrialWindow] = []
    # Prefer balanced fall + ADL slice from the end of meta.csv (held-out subjects).
    fall_indices = [i for i, r in enumerate(rows) if r.get("activity_code", "").startswith("F")]
    adl_indices = [i for i, r in enumerate(rows) if r.get("activity_code", "").startswith("D")]
    n_falls = min(len(fall_indices), max(1, max_trials // 2))
    n_adls = min(len(adl_indices), max(1, max_trials - n_falls))
    selected = fall_indices[-n_falls:] + adl_indices[-n_adls:]

    for idx in selected:
        row = rows[idx]
        raw = np.asarray(windows[idx], dtype=np.float32)
        phys = np.empty_like(raw)
        phys[:, :3] = raw[:, :3] / SISFALL_ADXL345_COUNTS_PER_G
        phys[:, 3:6] = raw[:, 3:6] * SISFALL_ITG3200_DPS_PER_LSB
        act = row.get("activity_code", "UNK")
        subj = row.get("subject", "SXX")
        tr = row.get("trial", "00")
        trials.append(
            TrialWindow(
                trial_id=f"SF-{subj}-{act}-{tr}-{idx}",
                device_id=f"SISFALL-{subj}",
                label="fall" if act.startswith("F") else "adl",
                source="sisfall_waist",
                activity_code=act,
                samples=phys,
            )
        )
    if burst_adl:
        rng = random.Random(99)
        for b_idx in range(15):
            trials.append(
                TrialWindow(
                    trial_id=f"SYN-BURST-D{b_idx:02d}",
                    device_id="SPARK-SIL-BURST",
                    label="adl",
                    source="synthetic",
                    activity_code="D01",
                    samples=_make_synthetic_window(
                        rng, (0.4, 0.3, 1.6 + (b_idx % 4) * 0.2), (18.0, 20.0, 10.0)
                    ),
                )
            )
    return trials


def build_wire_payload(
    event_id: str,
    device_id: str,
    timestamp_ms: int,
    confidence: float,
    peak_features: dict[str, float],
    firmware_version: str = "v1.0.0-sil",
) -> bytes:
    """Serialize a Wire Format v1 JSON payload matching docs/WIRE_FORMAT_v1.md."""
    payload = {
        "event_id": event_id,
        "device_id": device_id,
        "firmware_version": firmware_version,
        "timestamp_ms": int(timestamp_ms) & UINT32_MAX,
        "confidence": round(float(confidence), 6),
        "peak_features": {ch: float(peak_features[ch]) for ch in IMU_CHANNELS},
    }
    return json.dumps(payload).encode("utf-8")


def _post_replay_http(gateway_url: str, raw_payload: bytes, timeout_s: float = 30.0) -> int:
    """POST a single Wire Format v1 payload to /api/replay and return HTTP status."""
    url = gateway_url.rstrip("/") + "/api/replay"
    req = urllib.request.Request(
        url,
        data=raw_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def run_sil_emulation(
    *,
    source: str = "auto",
    sisfall_dir: Path | None = None,
    model_path: Path | None = None,
    force_mock: bool = False,
    out_dir: Path = Path("data/sil_events"),
    gateway_url: str | None = None,
    drop_rate: float = 0.0,
    corrupt_json: bool = False,
    burst_adl: bool = False,
    clock_wrap: bool = False,
    max_trials: int = 12,
    seed: int = 42,
    fall_threshold: float = DEFAULT_FALL_THRESHOLD,
) -> EmulatorSummary:
    """Execute the end-to-end SIL pipeline and return a structured summary."""
    if not (0.0 <= drop_rate <= 1.0):
        raise ValueError(f"drop_rate must be between 0.0 and 1.0, got {drop_rate}")

    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    classifier = load_classifier(model_path, force_mock=force_mock)

    resolved_sisfall = _find_sisfall_dir(sisfall_dir) if source in {"auto", "sisfall"} else None
    if source == "sisfall" and resolved_sisfall is None:
        raise FileNotFoundError("SisFall processed dataset not found for --source sisfall")

    if resolved_sisfall is not None:
        trials = load_sisfall_trials(resolved_sisfall, max_trials=max_trials, burst_adl=burst_adl)
        source_mode = "sisfall_waist"
    else:
        trials = generate_synthetic_trials(seed=seed, burst_adl=burst_adl)
        source_mode = "synthetic"

    summary = EmulatorSummary(
        evidence_status="locally checked",
        source_mode=source_mode,
        inference_backend=classifier.name,
        notes=[
            "All metrics are locally checked SIL observations, not physical wearable measurements."
        ],
    )
    if source_mode == "sisfall_waist":
        summary.notes.append("SisFall trials are waist-mounted reference data, not wrist wearable.")

    store = JsonEventStore(store_dir=out_dir) if gateway_url is None else None
    explainer = get_explainer(model_path=None) if gateway_url is None else None
    gate = SilThresholdGate()

    base_ts_ms = (UINT32_MAX - 1500) if clock_wrap else 1_700_000_000
    prev_ts_ms = base_ts_ms

    for seq_idx, trial in enumerate(trials):
        summary.trials_streamed += 1
        start_ms = (base_ts_ms + seq_idx * 1000) & UINT32_MAX
        if clock_wrap and start_ms < prev_ts_ms:
            summary.clock_wrap_events += 1
        prev_ts_ms = start_ms

        triggered, trigger_ts_ms = gate.evaluate_window(trial.samples, start_ms)
        if not triggered:
            summary.layer1_filtered += 1
            continue
        summary.layer1_triggered += 1

        confidence = classifier.predict_fall_prob(trial.samples)
        if confidence < fall_threshold:
            continue
        summary.layer2_confirmed += 1

        event_id = f"SIL-{seq_idx + 1:03d}-{trial.activity_code}"
        peaks = extract_peak_features(trial.samples)
        raw_payload = build_wire_payload(
            event_id=event_id,
            device_id=trial.device_id,
            timestamp_ms=trigger_ts_ms,
            confidence=confidence,
            peak_features=peaks,
        )
        summary.wire_packets_generated += 1

        # Fault injection: deterministic packet drop
        if drop_rate > 0.0 and rng.random() < drop_rate:
            summary.wire_packets_dropped += 1
            logger.info("Fault injection dropped packet %s", event_id)
            continue

        # Ingest via HTTP gateway or local in-process pipeline
        if gateway_url is not None:
            status = _post_replay_http(gateway_url, raw_payload)
            if status in (200, 201):
                summary.gateway_ingested += 1
                summary.event_ids.append(event_id)
            else:
                summary.gateway_errors += 1
                logger.warning("Gateway POST /api/replay returned HTTP %d for %s", status, event_id)
        else:
            event = parse_event(raw_payload)
            assert store is not None and explainer is not None
            pdf_path = handle_event(event, store, explainer, out_dir)
            html_path = out_dir / f"SPARK_Report_{event.event_id}.html"
            summary.gateway_ingested += 1
            summary.event_ids.append(event_id)
            summary.artifacts.append(str(pdf_path))
            if html_path.is_file():
                summary.artifacts.append(str(html_path))

    # Fault injection: corrupt JSON frames must be rejected cleanly
    if corrupt_json:
        corrupt_samples = [
            b"{invalid json",
            b'{"event_id": "BAD-001"}',
            b"\xff\xfe\x00not-utf8",
        ]
        for bad_frame in corrupt_samples:
            summary.corrupt_frames_injected += 1
            if gateway_url is not None:
                status = _post_replay_http(gateway_url, bad_frame)
                if status == 400:
                    summary.corrupt_frames_rejected += 1
                else:
                    summary.gateway_errors += 1
            else:
                try:
                    parse_event(bad_frame)
                except WireFormatError:
                    summary.corrupt_frames_rejected += 1
                else:
                    summary.gateway_errors += 1

    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SPARK SIL Wearable Emulator (Layer 1 -> Layer 2 -> Wire v1 -> Gateway)"
    )
    parser.add_argument(
        "--source",
        choices=["auto", "synthetic", "sisfall"],
        default="auto",
        help="Input trial source (default: auto)",
    )
    parser.add_argument(
        "--sisfall-dir",
        type=Path,
        default=None,
        help="Explicit path to processed SisFall directory (windows.npy + meta.csv)",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=Path("data/processed_sisfall/model/spark_cnn_int8_upgraded.tflite"),
        help="Path to INT8 .tflite model (falls back to mock if unavailable)",
    )
    parser.add_argument(
        "--mock-model",
        action="store_true",
        help="Force deterministic mock classifier (CI-safe)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("data/sil_events"),
        help="Output directory for JSON store and HTML/PDF dossiers",
    )
    parser.add_argument(
        "--gateway-url",
        default=None,
        help="Optional HTTP URL of running gateway/server.py (uses POST /api/replay)",
    )
    parser.add_argument(
        "--drop-rate",
        type=float,
        default=0.0,
        help="Packet drop fault injection rate in [0.0, 1.0] (default: 0.0)",
    )
    parser.add_argument(
        "--corrupt-json",
        action="store_true",
        help="Inject malformed JSON / missing-field / non-UTF8 frames",
    )
    parser.add_argument(
        "--burst-adl",
        action="store_true",
        help="Inject high-frequency synthetic ADL burst windows",
    )
    parser.add_argument(
        "--clock-wrap",
        action="store_true",
        help="Simulate uint32 timestamp_ms wraparound across 0xFFFFFFFF",
    )
    parser.add_argument(
        "--max-trials",
        type=int,
        default=12,
        help="Maximum SisFall trials to stream (default: 12)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Deterministic PRNG seed (default: 42)",
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Optional path to write structured summary JSON",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = build_arg_parser().parse_args(argv)
    summary = run_sil_emulation(
        source=args.source,
        sisfall_dir=args.sisfall_dir,
        model_path=args.model,
        force_mock=args.mock_model,
        out_dir=args.out_dir,
        gateway_url=args.gateway_url,
        drop_rate=args.drop_rate,
        corrupt_json=args.corrupt_json,
        burst_adl=args.burst_adl,
        clock_wrap=args.clock_wrap,
        max_trials=args.max_trials,
        seed=args.seed,
    )
    payload = summary.to_dict()
    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if summary.gateway_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
