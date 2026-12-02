"""Unit tests for tools/bambu_workflow.py."""

from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

import pytest

from tools.bambu_workflow import (
    ANYCUBIC_TPU_95A_OVERRIDES,
    build_flattened_preset_bundle,
    build_tpu_safe_start_gcode,
    install_user_filament_preset,
    install_user_machine_preset,
    load_bambu_conf,
    parse_slice_info_from_3mf,
    resolve_preset_chain,
    slice_stl,
    validate_stl,
)


def _write_binary_stl(path: Path, triangles: list[tuple[tuple[float, float, float], ...]]) -> None:
    """Write a minimal binary STL file from a list of 3-vertex triangles."""
    header = b"test binary stl".ljust(80, b"\x00")
    chunks = [header, struct.pack("<I", len(triangles))]
    for v1, v2, v3 in triangles:
        chunks.append(struct.pack("<12fH", 0.0, 0.0, 0.0, *v1, *v2, *v3, 0))
    path.write_bytes(b"".join(chunks))


def _cube_triangles(size: float) -> list[tuple[tuple[float, float, float], ...]]:
    """Return 12 consistently oriented triangles for a closed axis-aligned cube [0, size]^3."""
    s = size
    v = [
        (0.0, 0.0, 0.0),  # 0
        (s, 0.0, 0.0),  # 1
        (s, s, 0.0),  # 2
        (0.0, s, 0.0),  # 3
        (0.0, 0.0, s),  # 4
        (s, 0.0, s),  # 5
        (s, s, s),  # 6
        (0.0, s, s),  # 7
    ]
    return [
        (v[0], v[2], v[1]),
        (v[0], v[3], v[2]),  # bottom
        (v[4], v[5], v[6]),
        (v[4], v[6], v[7]),  # top
        (v[0], v[1], v[5]),
        (v[0], v[5], v[4]),  # front
        (v[1], v[2], v[6]),
        (v[1], v[6], v[5]),  # right
        (v[2], v[3], v[7]),
        (v[2], v[7], v[6]),  # back
        (v[3], v[0], v[4]),
        (v[3], v[4], v[7]),  # left
    ]


def test_load_bambu_conf_strips_md5_footer(tmp_path: Path) -> None:
    conf_file = tmp_path / "BambuStudio.conf"
    conf_file.write_text(
        '{\n  "app": {"preset_folder": "12345678", "version": "02.09.02.62"}\n}\n'
        "# MD5 checksum 54AD7A373D7ED806C25E721F8417E748\n",
        encoding="utf-8",
    )
    parsed = load_bambu_conf(conf_file)
    assert parsed["app"]["preset_folder"] == "12345678"
    assert parsed["app"]["version"] == "02.09.02.62"


def test_resolve_preset_chain_inherits_include_and_overrides(tmp_path: Path) -> None:
    system_dir = tmp_path / "system" / "BBL"
    (system_dir / "machine").mkdir(parents=True)
    (system_dir / "filament").mkdir(parents=True)

    (system_dir / "machine" / "base_machine.json").write_text(
        json.dumps(
            {
                "type": "machine",
                "name": "base_machine",
                "instantiation": "false",
                "gcode_flavor": "marlin",
                "nozzle_diameter": ["0.4"],
            }
        ),
        encoding="utf-8",
    )
    (system_dir / "machine" / "start_tpl.json").write_text(
        json.dumps({"machine_start_gcode": "G28\n"}),
        encoding="utf-8",
    )
    (system_dir / "machine" / "Bambu Lab A1 0.4 nozzle.json").write_text(
        json.dumps(
            {
                "type": "machine",
                "name": "Bambu Lab A1 0.4 nozzle",
                "inherits": "base_machine",
                "include": ["start_tpl"],
                "instantiation": "true",
                "printer_model": "Bambu Lab A1",
            }
        ),
        encoding="utf-8",
    )

    (system_dir / "filament" / "fdm_filament_tpu.json").write_text(
        json.dumps(
            {
                "type": "filament",
                "name": "fdm_filament_tpu",
                "instantiation": "false",
                "nozzle_temperature": ["240"],
                "filament_retraction_length": ["0.4"],
            }
        ),
        encoding="utf-8",
    )
    (system_dir / "filament" / "Generic TPU @BBL A1.json").write_text(
        json.dumps(
            {
                "type": "filament",
                "name": "Generic TPU @BBL A1",
                "inherits": "fdm_filament_tpu",
                "instantiation": "true",
                "hot_plate_temp": ["45"],
            }
        ),
        encoding="utf-8",
    )

    machine = resolve_preset_chain("Bambu Lab A1 0.4 nozzle", "machine", system_dir)
    assert machine["printer_model"] == "Bambu Lab A1"
    assert machine["gcode_flavor"] == "marlin"
    assert machine["machine_start_gcode"] == "G28\n"
    assert "inherits" not in machine
    assert "include" not in machine

    filament = resolve_preset_chain(
        "Generic TPU @BBL A1",
        "filament",
        system_dir,
        overrides=ANYCUBIC_TPU_95A_OVERRIDES,
    )
    assert filament["nozzle_temperature"] == ["220"]
    assert filament["nozzle_temperature_initial_layer"] == ["225"]
    assert filament["hot_plate_temp"] == ["45"]
    assert filament["filament_retraction_length"] == ["0.4"]


def test_validate_stl_closed_oversized_and_open_mesh(tmp_path: Path) -> None:
    good_stl = tmp_path / "good.stl"
    _write_binary_stl(good_stl, _cube_triangles(20.0))
    res_good = validate_stl(good_stl)
    assert res_good.format == "binary"
    assert res_good.triangle_count == 12
    assert res_good.bounds_mm == {"x": 20.0, "y": 20.0, "z": 20.0}
    assert res_good.fits_build_volume is True
    assert res_good.is_watertight_manifold is True

    big_stl = tmp_path / "big.stl"
    _write_binary_stl(big_stl, _cube_triangles(300.0))
    res_big = validate_stl(big_stl)
    assert res_big.fits_build_volume is False
    assert res_big.is_watertight_manifold is True

    open_stl = tmp_path / "open.stl"
    _write_binary_stl(open_stl, _cube_triangles(20.0)[:-1])
    res_open = validate_stl(open_stl)
    assert res_open.fits_build_volume is True
    assert res_open.is_watertight_manifold is False


def test_parse_slice_info_from_3mf(tmp_path: Path) -> None:
    threemf = tmp_path / "sample.3mf"
    slice_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<config>"
        "<plate>"
        '<metadata key="prediction" value="1845"/>'
        '<metadata key="weight" value="4.12"/>'
        '<metadata key="support_used" value="false"/>'
        '<filament id="1" type="TPU" used_m="1.41" used_g="4.12"/>'
        "</plate>"
        "</config>"
    )
    gcode = (
        "; total layer number: 38\n"
        "; M104 S999 comment ignored\n"
        "M104 S225\n"
        "M140 S45\n"
        "M104 M S220 ; set nozzle temperature\n"
    )
    with zipfile.ZipFile(threemf, "w") as zf:
        zf.writestr("Metadata/slice_info.config", slice_xml)
        zf.writestr("Metadata/plate_1.gcode", gcode)

    metrics = parse_slice_info_from_3mf(threemf)
    assert metrics.prediction_seconds == 1845
    assert metrics.prediction_formatted == "30m 45s"
    assert metrics.weight_grams == pytest.approx(4.12)
    assert metrics.filament_meters == pytest.approx(1.41)
    assert metrics.layer_count == 38
    assert metrics.support_used is False
    assert metrics.nozzle_temps_c == [225, 220]
    assert metrics.bed_temps_c == [45]


def test_install_preset_and_slice_stl_command_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdata = tmp_path / "BambuStudio"
    system_dir = appdata / "system" / "BBL"
    for cat in ("machine", "process", "filament"):
        (system_dir / cat).mkdir(parents=True)
    (appdata / "BambuStudio.conf").write_text(
        json.dumps({"app": {"preset_folder": "12345678"}}),
        encoding="utf-8",
    )
    (system_dir / "machine" / "Bambu Lab A1 0.4 nozzle.json").write_text(
        json.dumps({"type": "machine", "name": "Bambu Lab A1 0.4 nozzle"}),
        encoding="utf-8",
    )
    (system_dir / "process" / "0.20mm Standard @BBL A1.json").write_text(
        json.dumps({"type": "process", "name": "0.20mm Standard @BBL A1"}),
        encoding="utf-8",
    )
    (system_dir / "filament" / "Generic TPU @BBL A1.json").write_text(
        json.dumps({"type": "filament", "name": "Generic TPU @BBL A1"}),
        encoding="utf-8",
    )

    json_path, info_path = install_user_filament_preset(appdata_dir=appdata)
    assert json_path.is_file()
    assert info_path.is_file()
    assert "12345678" in str(json_path)

    stl_path = tmp_path / "coupon.stl"
    _write_binary_stl(stl_path, _cube_triangles(15.0))
    out_dir = tmp_path / "out"
    fake_exe = tmp_path / "bambu-studio.exe"
    fake_exe.write_bytes(b"")

    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], cwd: str, **kwargs: object) -> object:
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        threemf = Path(cwd) / "coupon.3mf"
        with zipfile.ZipFile(threemf, "w") as zf:
            zf.writestr(
                "Metadata/slice_info.config",
                '<config><plate><metadata key="prediction" value="600"/></plate></config>',
            )
            zf.writestr("Metadata/plate_1.gcode", "; total layer number: 20\nM104 S220\nM140 S45\n")

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.bambu_workflow.subprocess.run", fake_run)
    report = slice_stl(stl_path, out_dir, appdata_dir=appdata, exe_path=fake_exe)
    assert Path(str(captured["cwd"])) == out_dir.resolve()
    cmd = list(captured["cmd"])  # type: ignore[arg-type]
    assert "--load-settings" in cmd
    assert "--load-filaments" in cmd
    assert "--slice" in cmd
    assert report["slice_metrics"]["layer_count"] == 20
    assert (out_dir / "slice_report.json").is_file()

    m, p, f = build_flattened_preset_bundle(tmp_path / "bundle", appdata_dir=appdata)
    assert json.loads(f.read_text(encoding="utf-8"))["nozzle_temperature"] == ["220"]
    assert m.is_file() and p.is_file()


def test_tpu_safe_start_gcode_and_indented_ceiling_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample_start = (
        "M620 S[initial_no_support_extruder]A\n"
        "    M104 S250\n"
        "    M620.1 E F100 T{flush_temperatures[initial_no_support_extruder]}\n"
        "    M109 S250 ;set nozzle to common flush temp\n"
        "    M109 S{flush_temperatures[initial_no_support_extruder]} H300\n"
    )
    safe_start = build_tpu_safe_start_gcode(sample_start)
    assert "250" not in safe_start
    assert "flush_temperatures" not in safe_start
    assert "M104 S{nozzle_temperature_initial_layer[initial_extruder]}" in safe_start
    assert "M109 S{nozzle_temperature_initial_layer[initial_extruder]} H300" in safe_start

    appdata = tmp_path / "BambuStudio"
    system_dir = appdata / "system" / "BBL"
    for cat in ("machine", "process", "filament"):
        (system_dir / cat).mkdir(parents=True)
    (appdata / "BambuStudio.conf").write_text(
        json.dumps({"app": {"preset_folder": "48865370"}}),
        encoding="utf-8",
    )
    (system_dir / "machine" / "Bambu Lab A1 0.4 nozzle.json").write_text(
        json.dumps(
            {
                "type": "machine",
                "name": "Bambu Lab A1 0.4 nozzle",
                "machine_start_gcode": sample_start,
            }
        ),
        encoding="utf-8",
    )
    (system_dir / "process" / "0.20mm Standard @BBL A1.json").write_text(
        json.dumps({"type": "process", "name": "0.20mm Standard @BBL A1", "wall_loops": "2"}),
        encoding="utf-8",
    )
    (system_dir / "filament" / "Generic TPU @BBL A1.json").write_text(
        json.dumps({"type": "filament", "name": "Generic TPU @BBL A1"}),
        encoding="utf-8",
    )

    mj, mi = install_user_machine_preset(appdata_dir=appdata)
    assert mj.is_file() and mi.is_file()
    assert "48865370" in str(mj)
    assert "250" not in json.loads(mj.read_text(encoding="utf-8"))["machine_start_gcode"]

    m, p, _ = build_flattened_preset_bundle(
        tmp_path / "bundle_4w",
        appdata_dir=appdata,
        process_overrides={"wall_loops": "4"},
    )
    assert "250" not in json.loads(m.read_text(encoding="utf-8"))["machine_start_gcode"]
    assert json.loads(p.read_text(encoding="utf-8"))["wall_loops"] == "4"

    stl_path = tmp_path / "coupon.stl"
    _write_binary_stl(stl_path, _cube_triangles(15.0))
    fake_exe = tmp_path / "bambu-studio.exe"
    fake_exe.write_bytes(b"")

    def fake_run_hot(cmd: list[str], cwd: str, **kwargs: object) -> object:
        threemf = Path(cwd) / "coupon.3mf"
        with zipfile.ZipFile(threemf, "w") as zf:
            zf.writestr(
                "Metadata/plate_1.gcode",
                "; total layer number: 10\n    M104 S250\n    M109 S250 H300\n",
            )

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Proc()

    monkeypatch.setattr("tools.bambu_workflow.subprocess.run", fake_run_hot)
    with pytest.raises(RuntimeError, match="exceeds TPU thermal ceiling"):
        slice_stl(
            stl_path, tmp_path / "hot_out", appdata_dir=appdata, exe_path=fake_exe, wall_loops=4
        )
