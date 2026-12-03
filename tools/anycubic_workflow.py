"""Anycubic Kobra 3 + TPU headless slicing workflow for AnycubicSlicerNext."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tools.bambu_workflow import StlValidationResult, resolve_preset_chain
from tools.bambu_workflow import validate_stl as _validate_stl

KOBRA3_BUILD_VOLUME_MM: tuple[float, float, float] = (255.0, 255.0, 260.0)
DEFAULT_MACHINE_PRESET = "Anycubic Kobra 3 0.4 nozzle"
DEFAULT_PROCESS_PRESET = "0.20mm Standard @Anycubic Kobra 3 0.4 nozzle"
DEFAULT_FILAMENT_PRESET = "Anycubic TPU @Anycubic Kobra 3 0.4 nozzle"
TPU_MAX_VOLUMETRIC_SPEED_MM3_S = 3.2
TPU_NOZZLE_CEILING_C = 230
DEFAULT_NOZZLE_TEMP_C = 220
DEFAULT_BED_TEMP_C = 45

TPU_FILAMENT_OVERRIDES: dict[str, Any] = {
    "filament_settings_id": [DEFAULT_FILAMENT_PRESET],
    "nozzle_temperature": [str(DEFAULT_NOZZLE_TEMP_C)],
    "nozzle_temperature_initial_layer": ["225"],
    "nozzle_temperature_range_low": ["200"],
    "nozzle_temperature_range_high": [str(TPU_NOZZLE_CEILING_C)],
    "filament_max_volumetric_speed": [str(TPU_MAX_VOLUMETRIC_SPEED_MM3_S)],
    "hot_plate_temp": [str(DEFAULT_BED_TEMP_C)],
    "hot_plate_temp_initial_layer": [str(DEFAULT_BED_TEMP_C)],
    "compatible_printers": [DEFAULT_MACHINE_PRESET],
}


@dataclass(frozen=True)
class SliceMetrics:
    """G-code slicing estimates and reported nozzle/bed temperatures."""

    gcode_path: str
    metadata_path: str
    prediction_seconds: int | None
    prediction_formatted: str | None
    layer_count: int | None
    nozzle_temps_c: list[int]
    bed_temps_c: list[int]


def default_anycubic_exe() -> Path | None:
    """Locate AnycubicSlicerNext on Windows or via ANYCUBIC_SLICER_NEXT_EXE."""
    override = os.environ.get("ANYCUBIC_SLICER_NEXT_EXE")
    candidates = [Path(override)] if override else []
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    candidates.extend(
        [
            Path(program_files) / "AnycubicSlicerNext" / "AnycubicSlicerNext.exe",
            Path(program_files_x86) / "AnycubicSlicerNext" / "AnycubicSlicerNext.exe",
        ]
    )
    if local_appdata:
        candidates.append(
            Path(local_appdata) / "Programs" / "AnycubicSlicerNext" / "AnycubicSlicerNext.exe"
        )
    return next((path for path in candidates if path.is_file()), None)


def default_anycubic_appdata() -> Path:
    """Return AnycubicSlicerNext's configuration directory."""
    override = os.environ.get("ANYCUBIC_SLICER_NEXT_APPDATA")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "AnycubicSlicerNext"
    return Path.home() / "AppData" / "Roaming" / "AnycubicSlicerNext"


def validate_stl(stl_path: Path) -> StlValidationResult:
    """Validate STL bounds and manifoldness against the Kobra 3 build volume."""
    return _validate_stl(stl_path, build_volume_mm=KOBRA3_BUILD_VOLUME_MM)


def _find_profile_root(appdata_dir: Path, exe_path: Path | None) -> Path:
    """Find Anycubic's system profiles in its user data or installation resources."""
    candidates = [appdata_dir / "system" / "Anycubic"]
    if exe_path is not None:
        candidates.extend(
            [
                exe_path.parent / "resources" / "profiles" / "Anycubic",
                exe_path.parent / "resources" / "profiles",
            ]
        )
    for candidate in candidates:
        if all((candidate / category).is_dir() for category in ("machine", "process", "filament")):
            return candidate
    raise FileNotFoundError(
        "Anycubic system profiles not found; expected machine, process, and filament "
        f"directories under {candidates}"
    )


def build_flattened_preset_bundle(
    output_dir: Path,
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
) -> tuple[Path, Path, Path]:
    """Write standalone Kobra 3 machine, process, and TPU profile files."""
    appdata = appdata_dir or default_anycubic_appdata()
    profile_root = _find_profile_root(appdata, exe_path)
    preset_dir = output_dir / "presets"
    preset_dir.mkdir(parents=True, exist_ok=True)

    machine = resolve_preset_chain(DEFAULT_MACHINE_PRESET, "machine", profile_root)
    machine.update(
        {
            "printer_model": "Anycubic Kobra 3",
            "nozzle_diameter": ["0.4"],
            "printable_area": ["0x0", "255x0", "255x255", "0x255"],
            "printable_height": ["260"],
        }
    )
    process = resolve_preset_chain(DEFAULT_PROCESS_PRESET, "process", profile_root)
    filament = resolve_preset_chain(
        DEFAULT_FILAMENT_PRESET,
        "filament",
        profile_root,
        overrides=TPU_FILAMENT_OVERRIDES,
    )

    machine_path = preset_dir / "machine.json"
    process_path = preset_dir / "process.json"
    filament_path = preset_dir / "filament.json"
    for path, data in (
        (machine_path, machine),
        (process_path, process),
        (filament_path, filament),
    ):
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return machine_path, process_path, filament_path


def _format_seconds(seconds: int | None) -> str | None:
    """Format seconds as hours, minutes, and seconds."""
    if seconds is None:
        return None
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds_left = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {seconds_left}s"
    if minutes:
        return f"{minutes}m {seconds_left}s"
    return f"{seconds_left}s"


def parse_gcode_metrics(gcode_path: Path, metadata_path: Path) -> SliceMetrics:
    """Parse G9111 thermal fields, conventional temperature commands, and M73 R-time."""
    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    nozzle_temps: list[int] = []
    bed_temps: list[int] = []
    prediction_seconds: int | None = None

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if re.match(r"^G9111(?:\s|$)", stripped, re.IGNORECASE):
            for match in re.finditer(
                r"\b(bedTemp|extruderTemp)\s*(?:=|:)\s*(\d+(?:\.\d+)?)\b",
                stripped,
                re.IGNORECASE,
            ):
                value = int(round(float(match.group(2))))
                target = bed_temps if match.group(1).lower() == "bedtemp" else nozzle_temps
                if value > 0 and value not in target:
                    target.append(value)
            continue

        if prediction_seconds is None and re.match(r"^M73\b", stripped, re.IGNORECASE):
            m_normal = re.search(r"\bNormalR(\d+(?:\.\d+)?)s\b", stripped, re.IGNORECASE)
            if m_normal:
                prediction_seconds = int(round(float(m_normal.group(1))))
            else:
                m73 = re.match(r"^M73\b.*?\bR\s*(\d+(?:\.\d+)?)", stripped, re.IGNORECASE)
                if m73:
                    prediction_seconds = int(round(float(m73.group(1)) * 60))

        m_nozzle = re.match(r"^(?:M104|M109)\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", stripped)
        if m_nozzle:
            temp = int(round(float(m_nozzle.group(1))))
            if temp > 0 and temp not in nozzle_temps:
                nozzle_temps.append(temp)
        m_bed = re.match(r"^(?:M140|M190)\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", stripped)
        if m_bed:
            temp = int(round(float(m_bed.group(1))))
            if temp > 0 and temp not in bed_temps:
                bed_temps.append(temp)

    layer_match = re.search(r";\s*total layer number:\s*(\d+)", text, re.IGNORECASE)
    return SliceMetrics(
        gcode_path=str(gcode_path),
        metadata_path=str(metadata_path),
        prediction_seconds=prediction_seconds,
        prediction_formatted=_format_seconds(prediction_seconds),
        layer_count=int(layer_match.group(1)) if layer_match else None,
        nozzle_temps_c=nozzle_temps,
        bed_temps_c=bed_temps,
    )


def slice_stl(
    stl_path: Path,
    output_dir: Path,
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
    max_nozzle_temp_c: int = TPU_NOZZLE_CEILING_C,
) -> dict[str, Any]:
    """Validate and slice an STL to G-code without initiating a printer job."""
    stl_resolved = stl_path.resolve()
    validation = validate_stl(stl_resolved)
    if not validation.fits_build_volume:
        raise ValueError(
            f"STL bounds {validation.bounds_mm} exceed Anycubic Kobra 3 volume "
            f"{KOBRA3_BUILD_VOLUME_MM}"
        )

    exe = exe_path or default_anycubic_exe()
    if not exe or not exe.is_file():
        raise FileNotFoundError(
            "AnycubicSlicerNext.exe not found; pass --exe or set ANYCUBIC_SLICER_NEXT_EXE"
        )

    out_resolved = output_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    machine_path, process_path, filament_path = build_flattened_preset_bundle(
        out_resolved,
        appdata_dir=appdata_dir,
        exe_path=exe,
    )
    cmd = [
        str(exe),
        "--load-settings",
        f"{machine_path};{process_path}",
        "--load-filaments",
        str(filament_path),
        "--slice",
        "0",
        "--outputdir",
        str(out_resolved),
        str(stl_resolved),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(out_resolved),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"AnycubicSlicerNext CLI failed (exit={proc.returncode}):\n"
            f"CMD: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    gcode_path = out_resolved / "plate_1.gcode"
    metadata_path = out_resolved / "plate_1.gcode.metadata"
    missing = [path for path in (gcode_path, metadata_path) if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "AnycubicSlicerNext returned 0 but did not write expected output(s): "
            + ", ".join(str(path) for path in missing)
        )

    metrics = parse_gcode_metrics(gcode_path, metadata_path)
    exceeds_ceiling = [temp for temp in metrics.nozzle_temps_c if temp > max_nozzle_temp_c]
    report = {
        "printer": DEFAULT_MACHINE_PRESET,
        "filament": DEFAULT_FILAMENT_PRESET,
        "max_volumetric_speed_mm3_s": TPU_MAX_VOLUMETRIC_SPEED_MM3_S,
        "thermal_ceiling_c": max_nozzle_temp_c,
        "exceeds_thermal_ceiling": bool(exceeds_ceiling),
        "stl_validation": asdict(validation),
        "slice_metrics": asdict(metrics),
        "cli_command": cmd,
        "automated_printing": False,
    }
    (out_resolved / "slice_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    if exceeds_ceiling:
        raise RuntimeError(
            f"Exported G-code exceeds TPU thermal ceiling ({max_nozzle_temp_c} C): "
            f"{exceeds_ceiling}"
        )
    return report


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Anycubic Kobra 3 headless TPU slicing workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify-stl", help="Validate STL bounds and manifoldness")
    verify.add_argument("stl", type=Path)
    preset = sub.add_parser("build-preset", help="Build flattened Kobra 3 and TPU presets")
    preset.add_argument("--output-dir", type=Path, required=True)
    preset.add_argument("--appdata", type=Path, default=None)
    preset.add_argument("--exe", type=Path, default=None)
    slicing = sub.add_parser("slice", help="Validate and slice an STL without printing")
    slicing.add_argument("stl", type=Path)
    slicing.add_argument("--output-dir", type=Path, required=True)
    slicing.add_argument("--max-nozzle-temp", type=int, default=TPU_NOZZLE_CEILING_C)
    slicing.add_argument("--appdata", type=Path, default=None)
    slicing.add_argument("--exe", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the Anycubic Kobra 3 slicing workflow."""
    args = build_parser().parse_args(argv)
    if args.command == "verify-stl":
        result = validate_stl(args.stl)
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.fits_build_volume else 2
    if args.command == "build-preset":
        machine, process, filament = build_flattened_preset_bundle(
            args.output_dir, appdata_dir=args.appdata, exe_path=args.exe
        )
        print(
            json.dumps(
                {
                    "machine_json": str(machine),
                    "process_json": str(process),
                    "filament_json": str(filament),
                },
                indent=2,
            )
        )
        return 0
    report = slice_stl(
        args.stl,
        args.output_dir,
        appdata_dir=args.appdata,
        exe_path=args.exe,
        max_nozzle_temp_c=args.max_nozzle_temp,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
