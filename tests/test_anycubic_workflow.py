"""Tests for tools/anycubic_workflow.py."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from tools.anycubic_workflow import (
    DEFAULT_FILAMENT_PRESET,
    KOBRA3_BUILD_VOLUME_MM,
    TPU_FILAMENT_OVERRIDES,
    build_flattened_preset_bundle,
    parse_gcode_metrics,
    slice_stl,
    validate_stl,
)


def _write_binary_stl(path: Path, size: float) -> None:
    """Write a watertight cube binary STL."""
    vertices = [
        (0.0, 0.0, 0.0),
        (size, 0.0, 0.0),
        (size, size, 0.0),
        (0.0, size, 0.0),
        (0.0, 0.0, size),
        (size, 0.0, size),
        (size, size, size),
        (0.0, size, size),
    ]
    faces = [
        (0, 2, 1),
        (0, 3, 2),
        (4, 5, 6),
        (4, 6, 7),
        (0, 1, 5),
        (0, 5, 4),
        (1, 2, 6),
        (1, 6, 5),
        (2, 3, 7),
        (2, 7, 6),
        (3, 0, 4),
        (3, 4, 7),
    ]
    body = [b"test STL".ljust(80, b"\0"), struct.pack("<I", len(faces))]
    for face in faces:
        body.append(
            struct.pack(
                "<12fH",
                0.0,
                0.0,
                0.0,
                *vertices[face[0]],
                *vertices[face[1]],
                *vertices[face[2]],
                0,
            )
        )
    path.write_bytes(b"".join(body))


def _write_profiles(appdata: Path) -> None:
    """Create local system profiles with the preset names used by the workflow."""
    root = appdata / "system" / "Anycubic"
    for category in ("machine", "process", "filament"):
        (root / category).mkdir(parents=True)
    profiles = {
        "machine": {
            "name": "Anycubic Kobra 3 0.4 nozzle",
            "printer_model": "Anycubic Kobra 3",
            "nozzle_diameter": ["0.4"],
        },
        "process": {
            "name": "0.20mm Standard @Anycubic Kobra 3 0.4 nozzle",
            "layer_height": ["0.20"],
        },
        "filament": {
            "name": DEFAULT_FILAMENT_PRESET,
            "nozzle_temperature": ["240"],
            "filament_max_volumetric_speed": ["8"],
        },
    }
    for category, data in profiles.items():
        (root / category / f"{data['name']}.json").write_text(
            json.dumps(data), encoding="utf-8"
        )


def test_validate_stl_uses_kobra3_build_volume(tmp_path: Path) -> None:
    within = tmp_path / "within.stl"
    _write_binary_stl(within, 255.0)
    result = validate_stl(within)
    assert KOBRA3_BUILD_VOLUME_MM == (255.0, 255.0, 260.0)
    assert result.fits_build_volume is True
    assert result.is_watertight_manifold is True

    oversized = tmp_path / "oversized.stl"
    _write_binary_stl(oversized, 256.0)
    assert validate_stl(oversized).fits_build_volume is False


def test_build_flattened_preset_bundle_applies_tpu_limits(tmp_path: Path) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)

    machine, process, filament = build_flattened_preset_bundle(
        tmp_path / "out", appdata_dir=appdata
    )
    machine_data = json.loads(machine.read_text(encoding="utf-8"))
    assert machine_data["printer_model"] == "Anycubic Kobra 3"
    assert machine_data["nozzle_diameter"] == ["0.4"]
    assert machine_data["printable_height"] == ["260"]
    assert machine_data["printable_area"] == ["0x0", "255x0", "255x255", "0x255"]
    assert json.loads(process.read_text(encoding="utf-8"))["layer_height"] == ["0.20"]
    filament_data = json.loads(filament.read_text(encoding="utf-8"))
    assert filament_data["filament_settings_id"] == [DEFAULT_FILAMENT_PRESET]
    assert filament_data["filament_max_volumetric_speed"] == ["3.2"]
    assert filament_data["nozzle_temperature_range_high"] == ["230"]
    assert TPU_FILAMENT_OVERRIDES["compatible_printers"] == ["Anycubic Kobra 3 0.4 nozzle"]


def test_parse_gcode_metrics_reads_g9111_and_m73_r_time(tmp_path: Path) -> None:
    gcode = tmp_path / "plate_1.gcode"
    metadata = tmp_path / "plate_1.gcode.metadata"
    gcode.write_text(
        "; total layer number: 42\n"
        "; M104 S250 comment must be ignored\n"
        "G9111 bedTemp=45 extruderTemp=225\n"
        "M73 R18\n"
        "M73 R12\n"
        "G9111 bedTemp:50 extruderTemp:230\n"
        "M104 S220\n",
        encoding="utf-8",
    )
    metadata.write_text("{}", encoding="utf-8")

    metrics = parse_gcode_metrics(gcode, metadata)
    assert metrics.prediction_seconds == 12 * 60
    assert metrics.prediction_formatted == "12m 0s"
    assert metrics.layer_count == 42
    assert metrics.nozzle_temps_c == [225, 230, 220]
    assert metrics.bed_temps_c == [45, 50]


def test_slice_stl_uses_required_cli_outputs_and_never_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)
    stl = tmp_path / "cube.stl"
    _write_binary_stl(stl, 20.0)
    exe = tmp_path / "AnycubicSlicerNext.exe"
    exe.write_bytes(b"")
    output = tmp_path / "out"
    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], cwd: str, **kwargs: object) -> object:
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        destination = Path(cwd)
        (destination / "plate_1.gcode").write_text(
            "; total layer number: 20\n"
            "G9111 bedTemp=45 extruderTemp=225\n"
            "M73 R10\n",
            encoding="utf-8",
        )
        (destination / "plate_1.gcode.metadata").write_text("{}", encoding="utf-8")

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.anycubic_workflow.subprocess.run", fake_run)
    report = slice_stl(stl, output, appdata_dir=appdata, exe_path=exe)
    command = list(captured["cmd"])  # type: ignore[arg-type]
    assert "--load-settings" in command
    assert "--load-filaments" in command
    assert "--slice" in command
    assert command[command.index("--slice") + 1] == "0"
    assert "--outputdir" in command
    assert "--export-3mf" not in command
    assert "--print" not in command
    assert report["automated_printing"] is False
    assert report["slice_metrics"]["prediction_seconds"] == 600
    assert (output / "plate_1.gcode").is_file()
    assert (output / "plate_1.gcode.metadata").is_file()
    assert (output / "slice_report.json").is_file()


def test_slice_stl_rejects_g9111_temperature_above_tpu_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)
    stl = tmp_path / "cube.stl"
    _write_binary_stl(stl, 20.0)
    exe = tmp_path / "AnycubicSlicerNext.exe"
    exe.write_bytes(b"")

    def fake_run(cmd: list[str], cwd: str, **kwargs: object) -> object:
        destination = Path(cwd)
        (destination / "plate_1.gcode").write_text(
            "G9111 bedTemp=45 extruderTemp=231\n", encoding="utf-8"
        )
        (destination / "plate_1.gcode.metadata").write_text("{}", encoding="utf-8")

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.anycubic_workflow.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="exceeds TPU thermal ceiling"):
        slice_stl(stl, tmp_path / "out", appdata_dir=appdata, exe_path=exe)
