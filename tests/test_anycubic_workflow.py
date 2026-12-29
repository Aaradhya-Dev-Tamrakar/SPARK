"""Tests for tools/anycubic_workflow.py."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from tools.anycubic_workflow import (
    DEFAULT_FILAMENT_COLOR,
    DEFAULT_FILAMENT_PRESET,
    KOBRA2_NEO_BUILD_VOLUME_MM,
    KOBRA3_BUILD_VOLUME_MM,
    TPU_FILAMENT_OVERRIDES,
    build_flattened_preset_bundle,
    main,
    parse_gcode_metrics,
    slice_stl,
    validate_gcode_for_printer,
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
    """Create local system profiles for Kobra 3 and Kobra 2 Neo."""
    root = appdata / "system" / "Anycubic"
    for category in ("machine", "process", "filament"):
        (root / category).mkdir(parents=True)
    profiles = {
        "machine": [
            {
                "name": "Anycubic Kobra 3 0.4 nozzle",
                "printer_model": "Anycubic Kobra 3",
                "gcode_flavor": "klipper",
                "nozzle_diameter": ["0.4"],
            },
            {
                "name": "Anycubic Kobra 2 Neo 0.4 nozzle",
                "printer_model": "Anycubic Kobra 2 Neo",
                "gcode_flavor": "marlin",
                "nozzle_diameter": ["0.4"],
            },
        ],
        "process": [
            {
                "name": "0.20mm Standard @Anycubic Kobra 3 0.4 nozzle",
                "layer_height": ["0.20"],
            },
            {
                "name": "0.20mm Standard @Anycubic Kobra 2 Neo 0.4 nozzle",
                "layer_height": ["0.20"],
            },
        ],
        "filament": [
            {
                "name": DEFAULT_FILAMENT_PRESET,
                "nozzle_temperature": ["240"],
                "filament_max_volumetric_speed": ["8"],
                "default_filament_colour": [""],
            },
            {
                "name": "Anycubic PLA @Anycubic Kobra 3 0.4 nozzle",
                "nozzle_temperature": ["210"],
                "default_filament_colour": [""],
            },
            {
                "name": "Anycubic PLA @Anycubic Kobra 2 Neo 0.4 nozzle",
                "nozzle_temperature": ["190"],
                "default_filament_colour": [""],
            },
        ],
    }
    for category, entries in profiles.items():
        for data in entries:
            (root / category / f"{data['name']}.json").write_text(
                json.dumps(data), encoding="utf-8"
            )


def _sample_kobra3_gcode(
    *,
    bed_temp: int = 45,
    extruder_temp: int = 225,
    include_thumbnail: bool = False,
) -> str:
    thumb = (
        "; THUMBNAIL_BLOCK_START\n; thumbnail begin 230x110 4\n; AAAA\n"
        "; thumbnail end\n; THUMBNAIL_BLOCK_END\n"
        if include_thumbnail
        else ""
    )
    return (
        "; HEADER_BLOCK_START\n"
        "; total layer number: 20\n"
        "; HEADER_BLOCK_END\n"
        f"{thumb}"
        "; EXECUTABLE_BLOCK_START\n"
        f"G9111 bedTemp={bed_temp} extruderTemp={extruder_temp}\n"
        "M73 R10\n"
        "; EXECUTABLE_BLOCK_END\n"
        "; CONFIG_BLOCK_START = begin\n"
        "; gcode_flavor = klipper\n"
        "; printer_model = Anycubic Kobra 3\n"
        "; CONFIG_BLOCK_END = end\n"
        "; ams_info = begin\n; ams_info = end\n"
        "; statistics = begin\n; statistics = end\n"
    )


def _sample_kobra2_neo_gcode(
    *,
    include_g28: bool = True,
    include_g9111: bool = False,
    include_heat: bool = True,
) -> str:
    start_lines = []
    if include_g9111:
        start_lines.append("G9111 bedTemp=60 extruderTemp=220")
    if include_heat:
        start_lines.extend(
            [
                "M104 S220 ; set extruder temp",
                "M140 S60 ; set bed temp",
                "M190 S60 ; wait for bed temp",
                "M109 S220 ; wait for extruder temp",
            ]
        )
    if include_g28:
        start_lines.append("G28 ; move X/Y/Z to min endstops")
    return (
        "; HEADER_BLOCK_START\n"
        "; total layer number: 21\n"
        "; HEADER_BLOCK_END\n"
        "; THUMBNAIL_BLOCK_START\n; thumbnail begin 230x110 4\n; AAAA\n"
        "; thumbnail end\n; THUMBNAIL_BLOCK_END\n"
        "; EXECUTABLE_BLOCK_START\n" + "\n".join(start_lines) + "\n; EXECUTABLE_BLOCK_END\n"
        "; CONFIG_BLOCK_START = begin\n"
        "; gcode_flavor = marlin\n"
        "; printer_model = Anycubic Kobra 2 Neo\n"
        "; CONFIG_BLOCK_END = end\n"
        "; ams_info = begin\n; ams_info = end\n"
        "; statistics = begin\n; statistics = end\n"
    )


def test_validate_stl_uses_target_printer_build_volume(tmp_path: Path) -> None:
    within_k3 = tmp_path / "within_k3.stl"
    _write_binary_stl(within_k3, 255.0)
    result = validate_stl(within_k3)
    assert KOBRA3_BUILD_VOLUME_MM == (255.0, 255.0, 260.0)
    assert result.fits_build_volume is True
    assert result.is_watertight_manifold is True
    assert validate_stl(within_k3, printer="kobra2-neo").fits_build_volume is False

    within_k2 = tmp_path / "within_k2.stl"
    _write_binary_stl(within_k2, 220.0)
    assert KOBRA2_NEO_BUILD_VOLUME_MM == (220.0, 220.0, 250.0)
    assert validate_stl(within_k2, printer="kobra2-neo").fits_build_volume is True

    oversized = tmp_path / "oversized.stl"
    _write_binary_stl(oversized, 256.0)
    assert validate_stl(oversized).fits_build_volume is False


def test_build_flattened_preset_bundle_applies_tpu_limits_and_default_color(
    tmp_path: Path,
) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)

    machine, process, filament = build_flattened_preset_bundle(
        tmp_path / "out", appdata_dir=appdata
    )
    machine_data = json.loads(machine.read_text(encoding="utf-8"))
    assert machine_data["printer_model"] == "Anycubic Kobra 3"
    assert machine_data["gcode_flavor"] == "klipper"
    assert machine_data["nozzle_diameter"] == ["0.4"]
    assert machine_data["printable_height"] == ["260"]
    assert machine_data["printable_area"] == ["0x0", "255x0", "255x255", "0x255"]
    assert json.loads(process.read_text(encoding="utf-8"))["layer_height"] == ["0.20"]
    filament_data = json.loads(filament.read_text(encoding="utf-8"))
    assert filament_data["filament_settings_id"] == [DEFAULT_FILAMENT_PRESET]
    assert filament_data["filament_max_volumetric_speed"] == ["3.2"]
    assert filament_data["nozzle_temperature_range_high"] == ["230"]
    assert filament_data["default_filament_colour"] == [DEFAULT_FILAMENT_COLOR]
    assert TPU_FILAMENT_OVERRIDES["compatible_printers"] == ["Anycubic Kobra 3 0.4 nozzle"]


def test_build_flattened_preset_bundle_supports_kobra2_neo_pla(tmp_path: Path) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)

    machine, process, filament = build_flattened_preset_bundle(
        tmp_path / "out_k2",
        appdata_dir=appdata,
        printer="kobra2-neo",
        material="pla",
        filament_color="#F2754E",
    )
    machine_data = json.loads(machine.read_text(encoding="utf-8"))
    assert machine_data["printer_model"] == "Anycubic Kobra 2 Neo"
    assert machine_data["gcode_flavor"] == "marlin"
    assert machine_data["printable_area"] == ["0x0", "220x0", "220x220", "0x220"]
    assert machine_data["printable_height"] == ["250"]
    assert json.loads(process.read_text(encoding="utf-8"))["layer_height"] == ["0.20"]
    filament_data = json.loads(filament.read_text(encoding="utf-8"))
    assert filament_data["default_filament_colour"] == ["#F2754E"]
    assert filament_data["nozzle_temperature"] == ["190"]


def test_parse_gcode_metrics_reads_g9111_and_m73_r_time(tmp_path: Path) -> None:
    gcode = tmp_path / "plate_1.gcode"
    metadata = tmp_path / "plate_1.gcode.metadata"
    gcode.write_text(
        "; total layer number: 42\n"
        "; M104 S250 comment must be ignored\n"
        "G9111 bedTemp=45 extruderTemp=225\n"
        "M73 P0 R18\n"
        "M73 P100 R0\n"
        "G9111 bedTemp:50 extruderTemp:230\n"
        "M104 S220\n",
        encoding="utf-8",
    )
    metadata.write_text("{}", encoding="utf-8")

    metrics = parse_gcode_metrics(gcode, metadata)
    assert metrics.prediction_seconds == 18 * 60
    assert metrics.prediction_formatted == "18m 0s"
    assert metrics.layer_count == 42
    assert metrics.nozzle_temps_c == [225, 230, 220]
    assert metrics.bed_temps_c == [45, 50]


def test_validate_gcode_catches_kobra3_on_kobra2_neo_10133(tmp_path: Path) -> None:
    k3_gcode = tmp_path / "kobra3.gcode"
    k3_gcode.write_text(_sample_kobra3_gcode(bed_temp=60, extruder_temp=220), encoding="utf-8")

    k3_result = validate_gcode_for_printer(k3_gcode, printer="kobra3")
    assert k3_result.valid is True
    assert k3_result.has_g9111 is True
    assert k3_result.has_thumbnail_block is False
    assert any("THUMBNAIL_BLOCK_START" in w for w in k3_result.warnings)

    mismatch = validate_gcode_for_printer(k3_gcode, printer="kobra2-neo")
    assert mismatch.valid is False
    assert any("Printer mismatch" in err for err in mismatch.errors)
    assert any("flavor mismatch" in err for err in mismatch.errors)
    assert any("G9111" in err for err in mismatch.errors)
    assert any("G28" in err for err in mismatch.errors)


def test_validate_gcode_kobra2_neo_accepts_valid_and_rejects_missing_cmds(
    tmp_path: Path,
) -> None:
    good = tmp_path / "k2_good.gcode"
    good.write_text(_sample_kobra2_neo_gcode(), encoding="utf-8")
    good_res = validate_gcode_for_printer(good, printer="kobra2-neo")
    assert good_res.valid is True
    assert good_res.has_g28 is True
    assert good_res.has_nozzle_heat is True
    assert good_res.has_bed_heat is True
    assert good_res.errors == []

    no_g28 = tmp_path / "k2_no_g28.gcode"
    no_g28.write_text(_sample_kobra2_neo_gcode(include_g28=False), encoding="utf-8")
    assert validate_gcode_for_printer(no_g28, printer="kobra2-neo").valid is False

    no_heat = tmp_path / "k2_no_heat.gcode"
    no_heat.write_text(_sample_kobra2_neo_gcode(include_heat=False), encoding="utf-8")
    res_no_heat = validate_gcode_for_printer(no_heat, printer="kobra2-neo")
    assert res_no_heat.valid is False
    assert any("M104/M109" in err for err in res_no_heat.errors)
    assert any("M140/M190" in err for err in res_no_heat.errors)


def test_validate_gcode_cli_exit_codes(tmp_path: Path) -> None:
    gcode = tmp_path / "k2.gcode"
    gcode.write_text(_sample_kobra2_neo_gcode(), encoding="utf-8")
    assert main(["validate-gcode", str(gcode), "--printer", "kobra2-neo"]) == 0
    assert main(["validate-gcode", str(gcode), "--printer", "kobra3"]) == 2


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
        (destination / "plate_1.gcode").write_text(_sample_kobra3_gcode(), encoding="utf-8")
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
    assert report["gcode_validation"]["valid"] is True
    assert report["slice_metrics"]["prediction_seconds"] == 600
    assert (output / "plate_1.gcode").is_file()
    assert (output / "plate_1.gcode.metadata").is_file()
    assert (output / "slice_report.json").is_file()


def test_slice_stl_kobra2_neo_exports_3mf_and_copies_validated_gcode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)
    stl = tmp_path / "badge.stl"
    _write_binary_stl(stl, 20.0)
    exe = tmp_path / "AnycubicSlicerNext.exe"
    exe.write_bytes(b"")
    output = tmp_path / "out_k2"
    copy_dest = tmp_path / "usb" / "Kobra2Neo_badge.gcode"
    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], cwd: str, **kwargs: object) -> object:
        captured["cmd"] = cmd
        destination = Path(cwd)
        (destination / "plate_1.gcode").write_text(_sample_kobra2_neo_gcode(), encoding="utf-8")
        (destination / "plate_1.gcode.metadata").write_text("{}", encoding="utf-8")

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.anycubic_workflow.subprocess.run", fake_run)
    report = slice_stl(
        stl,
        output,
        appdata_dir=appdata,
        exe_path=exe,
        printer="kobra2-neo",
        material="pla",
        export_3mf=True,
        copy_gcode=copy_dest,
    )
    command = list(captured["cmd"])  # type: ignore[arg-type]
    assert "--export-3mf" in command
    assert report["printer_key"] == "kobra2-neo"
    assert report["gcode_flavor"] == "marlin"
    assert report["copied_gcode_path"] == str(copy_dest.resolve())
    assert copy_dest.is_file()


def test_slice_stl_blocks_copy_when_gcode_fails_10133_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdata = tmp_path / "AnycubicSlicerNext"
    _write_profiles(appdata)
    stl = tmp_path / "badge.stl"
    _write_binary_stl(stl, 20.0)
    exe = tmp_path / "AnycubicSlicerNext.exe"
    exe.write_bytes(b"")
    copy_dest = tmp_path / "usb" / "bad.gcode"

    def fake_run(cmd: list[str], cwd: str, **kwargs: object) -> object:
        destination = Path(cwd)
        (destination / "plate_1.gcode").write_text(_sample_kobra3_gcode(), encoding="utf-8")
        (destination / "plate_1.gcode.metadata").write_text("{}", encoding="utf-8")

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.anycubic_workflow.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="Error 10133 preflight"):
        slice_stl(
            stl,
            tmp_path / "out_bad",
            appdata_dir=appdata,
            exe_path=exe,
            printer="kobra2-neo",
            material="pla",
            copy_gcode=copy_dest,
        )
    assert not copy_dest.exists()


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
            _sample_kobra3_gcode(bed_temp=45, extruder_temp=231), encoding="utf-8"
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
