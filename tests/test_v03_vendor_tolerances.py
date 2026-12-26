"""Unit tests for the pure-Python v03 vendor tolerance sweep script."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "dev_logs"
    / "design-assets"
    / "shared-core-prototype-v03"
    / "check_vendor_tolerances.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("check_vendor_tolerances", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_nominal_zero_delta_passes_with_zero_collisions() -> None:
    mod = _load_module()
    res = mod.evaluate_delta(0.0)
    assert res["passes"] is True
    assert res["wall_issues"] == []
    assert res["pair_collisions"] == []
    assert res["rib_or_post_collisions"] == []
    assert res["pair_gaps_mm"]["battery_to_charger_mm"] > 1.5
    assert res["pair_gaps_mm"]["battery_to_mcu_mm"] > 7.0


def test_negative_deltas_do_not_trigger_wall_collisions() -> None:
    mod = _load_module()
    for delta in (-2.0, -1.0, -0.5):
        res = mod.evaluate_delta(delta)
        assert res["passes"] is True, f"unexpected flag at delta={delta}: {res}"
        assert res["wall_issues"] == []


def test_positive_one_mm_flags_expected_tight_margins() -> None:
    mod = _load_module()
    res = mod.evaluate_delta(1.0)
    assert res["passes"] is False
    wall_parts = {item["part"] for item in res["wall_issues"]}
    assert {"battery", "mcu", "switch"}.issubset(wall_parts)
    rib_obstacles = {item["obstacle"] for item in res["rib_or_post_collisions"]}
    assert "battery_side_rib" in rib_obstacles
    assert "battery_charger_divider" in rib_obstacles
    assert "mcu_side_rib" in rib_obstacles
    assert "lid_post_nw" in rib_obstacles


def test_positive_two_mm_flags_pair_collisions() -> None:
    mod = _load_module()
    res = mod.evaluate_delta(2.0)
    assert res["passes"] is False
    colliding_pairs = {tuple(sorted(item["pair"])) for item in res["pair_collisions"]}
    assert ("battery", "charger") in colliding_pairs
    assert ("mcu", "switch") in colliding_pairs
    assert res["pair_gaps_mm"]["battery_to_charger_mm"] == 0.0


def test_battery_swelling_20_percent_clears_lid() -> None:
    mod = _load_module()
    swell = mod.check_battery_swelling(1.2)
    assert swell["passes"] is True
    assert swell["swollen_thickness_mm"] == pytest.approx(7.44, abs=1e-3)
    assert swell["clearance_to_lid_mm"] == pytest.approx(3.06, abs=1e-3)


def test_measured_hw123e_imu_pocket_clearance_in_spec() -> None:
    mod = _load_module()
    imu = mod.check_imu_pocket_clearance()
    assert imu["within_0p2_to_0p8_mm"] is True
    assert imu["clearance_w_mm"] == pytest.approx(0.73, abs=1e-3)
    assert imu["clearance_l_mm"] == pytest.approx(0.35, abs=1e-3)


def test_usb_port_report_flags_22mm_prog_bridge() -> None:
    mod = _load_module()
    usb = mod.usb_port_report()
    assert usb["ports"]["CHG"]["bridge_span_mm"] == 10.0
    assert usb["ports"]["CHG"]["exceeds_v02_bridge"] is False
    assert usb["ports"]["PROG"]["bridge_span_mm"] == 22.0
    assert usb["ports"]["PROG"]["exceeds_v02_bridge"] is True


def test_run_sweep_metadata_and_evidence_label() -> None:
    mod = _load_module()
    report = mod.run_sweep()
    assert report["evidence_status"] == "locally_checked"
    assert report["core_outer_mm"] == [76.0, 88.0, 17.0]
    assert len(report["sweep"]) == len(mod.DEFAULT_DELTAS_MM)
    assert all("passes" in row for row in report["sweep"])


def test_cadquery_probe_handles_missing_dependency_cleanly() -> None:
    mod = _load_module()
    probe = mod._try_cadquery_check()
    assert "cadquery_available" in probe
    assert probe["status"] in {"skipped", "available_manual_run"}
