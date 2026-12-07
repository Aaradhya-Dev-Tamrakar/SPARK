"""Host and SisFall-replay verification tests for Layer 1 ThresholdGate."""

from __future__ import annotations

import csv
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MAIN = REPO_ROOT / "firmware" / "main"
TEST_GATE_CPP = REPO_ROOT / "firmware" / "test" / "test_gate.cpp"
GATE_CPP = FIRMWARE_MAIN / "layer1" / "gate.cpp"

MAGNITUDE_THRESHOLD_G = 2.5
QUEUE_TIMEOUT_MS = 10_000
SISFALL_ADXL345_COUNTS_PER_G = 256.0


def _find_gpp() -> str | None:
    """Locate a C++17 compiler on PATH or standard Windows MSYS2 path."""
    on_path = shutil.which("g++")
    if on_path:
        return on_path
    msys = Path(r"C:\msys64\ucrt64\bin\g++.exe")
    return str(msys) if msys.is_file() else None


def _find_sisfall_dir() -> Path | None:
    """Locate processed_sisfall in the active checkout or parent repo."""
    candidates = [REPO_ROOT / "data" / "processed_sisfall"]
    if REPO_ROOT.parent.name == ".worktrees":
        candidates.append(REPO_ROOT.parent.parent / "data" / "processed_sisfall")
    for cand in candidates:
        if (cand / "windows.npy").is_file() and (cand / "meta.csv").is_file():
            return cand
    return None


class _PyThresholdGate:
    """Python mirror of spark::layer1::ThresholdGate for host replay."""

    def __init__(self) -> None:
        self.queued = False
        self.last_peak_ms = 0

    def evaluate(self, ax: float, ay: float, az: float, timestamp_ms: int) -> bool:
        mag = math.sqrt(ax * ax + ay * ay + az * az)
        if self.queued and (timestamp_ms - self.last_peak_ms) > QUEUE_TIMEOUT_MS:
            self.queued = False
        if mag >= MAGNITUDE_THRESHOLD_G:
            self.last_peak_ms = timestamp_ms
            self.queued = True
            return True
        return False


def test_cpp_gate_host_suite(tmp_path: Path) -> None:
    """Compile and run firmware/test/test_gate.cpp with g++ when available."""
    gpp = _find_gpp()
    if gpp is None:
        pytest.skip("g++ not available in this environment")

    exe = tmp_path / "test_gate.exe"
    env = os.environ.copy()
    gpp_dir = str(Path(gpp).parent)
    env["PATH"] = f"{gpp_dir}{os.pathsep}{env.get('PATH', '')}"
    compile_res = subprocess.run(
        [
            gpp,
            "-std=c++17",
            f"-I{FIRMWARE_MAIN}",
            str(TEST_GATE_CPP),
            str(GATE_CPP),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert compile_res.returncode == 0, compile_res.stderr

    run_res = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert run_res.returncode == 0, run_res.stdout + run_res.stderr


def test_gate_python_mirror_brief_spike_and_timeout() -> None:
    """Verify immediate exceedance trigger and 10 s queue timeout semantics."""
    gate = _PyThresholdGate()
    assert not gate.evaluate(0.0, 0.0, 1.0, 0)
    assert gate.evaluate(2.6, 0.0, 0.0, 20)
    assert gate.queued
    assert not gate.evaluate(0.0, 0.0, 1.0, 5_000)
    assert gate.queued
    assert not gate.evaluate(0.0, 0.0, 1.0, 10_021)
    assert not gate.queued


def test_sisfall_trial_gate_replay() -> None:
    """Replay Layer 1 gate over SisFall trials when local dataset is present."""
    sisfall_dir = _find_sisfall_dir()
    if sisfall_dir is None:
        pytest.skip("data/processed_sisfall not present on disk")

    windows = np.load(sisfall_dir / "windows.npy", mmap_mode="r")
    with (sisfall_dir / "meta.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    assert len(rows) == windows.shape[0]

    # Group max magnitude per trial (ADXL345 counts / 256 -> g)
    trial_triggered: dict[tuple[str, str, str], bool] = {}
    trial_is_fall: dict[tuple[str, str, str], bool] = {}

    # Compute per-window exceedance vectorized first, then replay gate on trial peaks
    accel_g = windows[:, :, :3].astype(np.float64) / SISFALL_ADXL345_COUNTS_PER_G
    mags = np.linalg.norm(accel_g, axis=2)
    win_max = mags.max(axis=1)

    for idx, row in enumerate(rows):
        key = (row["subject"], row["activity_code"], row["trial"])
        trial_is_fall[key] = row["activity_code"].startswith("F")
        if trial_triggered.get(key):
            continue
        if win_max[idx] >= MAGNITUDE_THRESHOLD_G:
            gate = _PyThresholdGate()
            # Replay the winning window's samples at 100 Hz (10 ms step)
            triggered = any(
                gate.evaluate(
                    float(accel_g[idx, t, 0]),
                    float(accel_g[idx, t, 1]),
                    float(accel_g[idx, t, 2]),
                    t * 10,
                )
                for t in range(accel_g.shape[1])
            )
            trial_triggered[key] = triggered
        else:
            trial_triggered[key] = False

    falls = [k for k, is_fall in trial_is_fall.items() if is_fall]
    adls = [k for k, is_fall in trial_is_fall.items() if not is_fall]
    fall_pass_rate = sum(trial_triggered[k] for k in falls) / len(falls)
    adl_filter_rate = 1.0 - (sum(trial_triggered[k] for k in adls) / len(adls))

    assert fall_pass_rate >= 0.95, f"Expected >=95% fall pass rate, got {fall_pass_rate:.3f}"
    assert adl_filter_rate >= 0.65, f"Expected >=65% ADL pre-filter rate, got {adl_filter_rate:.3f}"
