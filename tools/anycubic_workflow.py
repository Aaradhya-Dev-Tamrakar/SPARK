"""Anycubic Kobra 3 and Kobra 2 Neo headless slicing workflow for AnycubicSlicerNext."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tools.bambu_workflow import StlValidationResult, resolve_preset_chain
from tools.bambu_workflow import validate_stl as _validate_stl

KOBRA3_BUILD_VOLUME_MM: tuple[float, float, float] = (255.0, 255.0, 260.0)
KOBRA2_NEO_BUILD_VOLUME_MM: tuple[float, float, float] = (220.0, 220.0, 250.0)
DEFAULT_MACHINE_PRESET = "Anycubic Kobra 3 0.4 nozzle"
DEFAULT_PROCESS_PRESET = "0.20mm Standard @Anycubic Kobra 3 0.4 nozzle"
DEFAULT_FILAMENT_PRESET = "Anycubic TPU @Anycubic Kobra 3 0.4 nozzle"
TPU_MAX_VOLUMETRIC_SPEED_MM3_S = 3.2
TPU_NOZZLE_CEILING_C = 230
DEFAULT_NOZZLE_TEMP_C = 220
DEFAULT_BED_TEMP_C = 45
DEFAULT_FILAMENT_COLOR = "#1A1A1A"

MATERIAL_DEFAULT_CEILINGS_C: dict[str, int] = {
    "tpu": TPU_NOZZLE_CEILING_C,
    "pla": 230,
    "petg": 260,
}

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
class PrinterProfile:
    """Anycubic machine geometry, firmware flavor, and stock preset names."""

    key: str
    machine_preset: str
    printer_model: str
    gcode_flavor: str
    build_volume_mm: tuple[float, float, float]
    default_process_preset: str
    filament_presets: dict[str, str]

    @property
    def printable_area(self) -> list[str]:
        width = int(self.build_volume_mm[0])
        depth = int(self.build_volume_mm[1])
        return ["0x0", f"{width}x0", f"{width}x{depth}", f"0x{depth}"]


PRINTER_PROFILES: dict[str, PrinterProfile] = {
    "kobra3": PrinterProfile(
        key="kobra3",
        machine_preset=DEFAULT_MACHINE_PRESET,
        printer_model="Anycubic Kobra 3",
        gcode_flavor="klipper",
        build_volume_mm=KOBRA3_BUILD_VOLUME_MM,
        default_process_preset=DEFAULT_PROCESS_PRESET,
        filament_presets={
            "tpu": DEFAULT_FILAMENT_PRESET,
            "pla": "Anycubic PLA @Anycubic Kobra 3 0.4 nozzle",
            "petg": "Anycubic PETG @Anycubic Kobra 3 0.4 nozzle",
        },
    ),
    "kobra2-neo": PrinterProfile(
        key="kobra2-neo",
        machine_preset="Anycubic Kobra 2 Neo 0.4 nozzle",
        printer_model="Anycubic Kobra 2 Neo",
        gcode_flavor="marlin",
        build_volume_mm=KOBRA2_NEO_BUILD_VOLUME_MM,
        default_process_preset="0.20mm Standard @Anycubic Kobra 2 Neo 0.4 nozzle",
        filament_presets={
            "pla": "Anycubic PLA @Anycubic Kobra 2 Neo 0.4 nozzle",
            "petg": "Anycubic PETG @Anycubic Kobra 2 Neo 0.4 nozzle",
        },
    ),
}

_PRINTER_ALIASES: dict[str, str] = {
    "kobra3": "kobra3",
    "kobra-3": "kobra3",
    "kobra_3": "kobra3",
    "anycubic kobra 3": "kobra3",
    "anycubic kobra 3 0.4 nozzle": "kobra3",
    "kobra2-neo": "kobra2-neo",
    "kobra2_neo": "kobra2-neo",
    "kobra2neo": "kobra2-neo",
    "kobra-2-neo": "kobra2-neo",
    "anycubic kobra 2 neo": "kobra2-neo",
    "anycubic kobra 2 neo 0.4 nozzle": "kobra2-neo",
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


@dataclass(frozen=True)
class GcodeValidationResult:
    """Preflight check result for Anycubic Error 10133 compatibility."""

    gcode_path: str
    target_printer: str
    expected_printer_model: str
    expected_gcode_flavor: str
    detected_printer_model: str | None
    detected_gcode_flavor: str | None
    has_header_block: bool
    has_executable_block: bool
    has_config_block: bool
    has_thumbnail_block: bool
    has_g9111: bool
    has_g28: bool
    has_nozzle_heat: bool
    has_bed_heat: bool
    valid: bool
    errors: list[str]
    warnings: list[str]


def resolve_printer_profile(printer: str = "kobra3") -> PrinterProfile:
    """Resolve a printer CLI key or full preset name to a PrinterProfile."""
    normalized = " ".join(printer.strip().lower().split())
    key = _PRINTER_ALIASES.get(normalized)
    if key is None:
        supported = ", ".join(sorted(PRINTER_PROFILES))
        raise ValueError(f"Unsupported Anycubic printer '{printer}'; expected one of: {supported}")
    return PRINTER_PROFILES[key]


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


def validate_stl(stl_path: Path, printer: str = "kobra3") -> StlValidationResult:
    """Validate STL bounds and manifoldness against the target printer build volume."""
    profile = resolve_printer_profile(printer)
    return _validate_stl(stl_path, build_volume_mm=profile.build_volume_mm)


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


def _resolve_filament_preset(
    profile: PrinterProfile,
    material: str,
    filament_preset: str | None,
) -> str:
    if filament_preset:
        return filament_preset
    mat = material.strip().lower()
    preset = profile.filament_presets.get(mat)
    if preset is None:
        supported = ", ".join(sorted(profile.filament_presets))
        raise ValueError(
            f"No stock '{material}' filament preset configured for {profile.printer_model}; "
            f"choose from [{supported}] or pass --filament-preset explicitly."
        )
    return preset


def build_flattened_preset_bundle(
    output_dir: Path,
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
    *,
    printer: str = "kobra3",
    material: str = "tpu",
    filament_preset: str | None = None,
    process_preset: str | None = None,
    filament_color: str = DEFAULT_FILAMENT_COLOR,
) -> tuple[Path, Path, Path]:
    """Write standalone Anycubic machine, process, and filament profile JSON files."""
    profile = resolve_printer_profile(printer)
    mat = material.strip().lower()
    resolved_process = process_preset or profile.default_process_preset
    resolved_filament = _resolve_filament_preset(profile, mat, filament_preset)

    appdata = appdata_dir or default_anycubic_appdata()
    profile_root = _find_profile_root(appdata, exe_path)
    preset_dir = output_dir / "presets"
    preset_dir.mkdir(parents=True, exist_ok=True)

    machine = resolve_preset_chain(profile.machine_preset, "machine", profile_root)
    machine.update(
        {
            "printer_model": profile.printer_model,
            "gcode_flavor": profile.gcode_flavor,
            "nozzle_diameter": ["0.4"],
            "printable_area": profile.printable_area,
            "printable_height": [str(int(profile.build_volume_mm[2]))],
        }
    )
    process = resolve_preset_chain(resolved_process, "process", profile_root)

    overrides: dict[str, Any] = {}
    if mat == "tpu" and filament_preset is None:
        overrides.update(TPU_FILAMENT_OVERRIDES)
        overrides["compatible_printers"] = [profile.machine_preset]
        overrides["filament_settings_id"] = [resolved_filament]

    filament = resolve_preset_chain(
        resolved_filament,
        "filament",
        profile_root,
        overrides=overrides or None,
    )
    existing_colors = filament.get("default_filament_colour")
    if not existing_colors or (
        isinstance(existing_colors, list) and not any(str(c).strip() for c in existing_colors)
    ):
        filament["default_filament_colour"] = [filament_color]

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


def _extract_config_comment(text: str, key: str) -> str | None:
    match = re.search(rf"^\s*;\s*{re.escape(key)}\s*=\s*(.+?)\s*$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def validate_gcode_for_printer(
    gcode_path: Path,
    printer: str = "kobra3",
) -> GcodeValidationResult:
    """Validate an exported Anycubic G-code file against Error 10133 compatibility rules."""
    profile = resolve_printer_profile(printer)
    text = gcode_path.read_text(encoding="utf-8", errors="replace")

    has_header = "; HEADER_BLOCK_START" in text and "; HEADER_BLOCK_END" in text
    has_exec = "; EXECUTABLE_BLOCK_START" in text and "; EXECUTABLE_BLOCK_END" in text
    has_config = "; CONFIG_BLOCK_START" in text and "; CONFIG_BLOCK_END" in text
    has_thumbnail = "; THUMBNAIL_BLOCK_START" in text or "; thumbnail begin" in text

    detected_model = _extract_config_comment(text, "printer_model")
    detected_flavor = _extract_config_comment(text, "gcode_flavor")

    exec_body = text
    if has_exec:
        start_idx = text.find("; EXECUTABLE_BLOCK_START")
        end_idx = text.find("; EXECUTABLE_BLOCK_END", start_idx)
        if end_idx > start_idx:
            exec_body = text[start_idx:end_idx]

    has_g9111 = False
    g9111_bed_ok = False
    g9111_extruder_ok = False
    has_g28 = False
    has_m104_pos = False
    has_m109_pos = False
    has_m140_pos = False
    has_m190_pos = False

    for raw_line in exec_body.splitlines():
        line = raw_line.split(";", 1)[0].strip()
        if not line:
            continue
        if re.match(r"^G9111(?:\s|$)", line, re.IGNORECASE):
            has_g9111 = True
            bed_m = re.search(r"\bbedTemp\s*(?:=|:)\s*(\d+(?:\.\d+)?)\b", line, re.IGNORECASE)
            ext_m = re.search(r"\bextruderTemp\s*(?:=|:)\s*(\d+(?:\.\d+)?)\b", line, re.IGNORECASE)
            if bed_m and float(bed_m.group(1)) > 0:
                g9111_bed_ok = True
            if ext_m and float(ext_m.group(1)) > 0:
                g9111_extruder_ok = True
        elif re.match(r"^G28(?:\s|$)", line, re.IGNORECASE):
            has_g28 = True
        elif m := re.match(r"^M104\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", line, re.IGNORECASE):
            if float(m.group(1)) > 0:
                has_m104_pos = True
        elif m := re.match(r"^M109\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", line, re.IGNORECASE):
            if float(m.group(1)) > 0:
                has_m109_pos = True
        elif m := re.match(r"^M140\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", line, re.IGNORECASE):
            if float(m.group(1)) > 0:
                has_m140_pos = True
        elif m := re.match(r"^M190\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)", line, re.IGNORECASE):
            if float(m.group(1)) > 0:
                has_m190_pos = True

    has_nozzle_heat = g9111_extruder_ok or has_m104_pos or has_m109_pos
    has_bed_heat = g9111_bed_ok or has_m140_pos or has_m190_pos

    errors: list[str] = []
    warnings: list[str] = []

    if not has_header:
        errors.append("Missing ; HEADER_BLOCK_START / ; HEADER_BLOCK_END metadata block.")
    if not has_exec:
        errors.append("Missing ; EXECUTABLE_BLOCK_START / ; EXECUTABLE_BLOCK_END block.")
    if not has_config:
        errors.append("Missing ; CONFIG_BLOCK_START / ; CONFIG_BLOCK_END block.")

    if detected_model is not None and detected_model.lower() != profile.printer_model.lower():
        errors.append(
            f"Printer mismatch (Error 10133 risk): G-code targets '{detected_model}', "
            f"expected '{profile.printer_model}'."
        )
    elif detected_model is None and has_config:
        warnings.append("CONFIG_BLOCK does not declare printer_model.")

    if detected_flavor is not None and detected_flavor.lower() != profile.gcode_flavor.lower():
        errors.append(
            f"G-code flavor mismatch (Error 10133 risk): file is '{detected_flavor}', "
            f"expected '{profile.gcode_flavor}' for {profile.printer_model}."
        )
    elif detected_flavor is None and has_config:
        warnings.append("CONFIG_BLOCK does not declare gcode_flavor.")

    if profile.gcode_flavor == "marlin":
        if has_g9111:
            errors.append(
                f"Incompatible Kobra 3 macro G9111 found in Marlin file for {profile.printer_model} "
                "(causes Error 10133)."
            )
        if not has_g28:
            errors.append("Missing G28 homing command required by Marlin firmware (Error 10133).")
        if not (has_m104_pos or has_m109_pos):
            errors.append("Missing positive M104/M109 nozzle heating command (Error 10133).")
        if not (has_m140_pos or has_m190_pos):
            errors.append("Missing positive M140/M190 bed heating command (Error 10133).")
        if has_m104_pos and not has_m109_pos:
            warnings.append("No M109 wait-for-nozzle-temp command detected.")
        if has_m140_pos and not has_m190_pos:
            warnings.append("No M190 wait-for-bed-temp command detected.")
    else:
        kobra3_macro_ok = has_g9111 and g9111_bed_ok and g9111_extruder_ok
        explicit_start_ok = has_g28 and has_m109_pos and has_m190_pos
        if not (kobra3_macro_ok or explicit_start_ok):
            errors.append(
                "Missing Kobra 3 startup sequence: expected G9111 with positive bedTemp and "
                "extruderTemp, or explicit G28 + M109 + M190 (Error 10133)."
            )

    if not has_thumbnail:
        warnings.append(
            "Missing ; THUMBNAIL_BLOCK_START / ; thumbnail begin block (headless CLI omits "
            "GL thumbnails; touchscreen preview will be blank)."
        )
    if "; statistics = begin" not in text:
        warnings.append("Missing ; statistics block.")
    if "; ams_info = begin" not in text:
        warnings.append("Missing ; ams_info block.")

    return GcodeValidationResult(
        gcode_path=str(gcode_path),
        target_printer=profile.key,
        expected_printer_model=profile.printer_model,
        expected_gcode_flavor=profile.gcode_flavor,
        detected_printer_model=detected_model,
        detected_gcode_flavor=detected_flavor,
        has_header_block=has_header,
        has_executable_block=has_exec,
        has_config_block=has_config,
        has_thumbnail_block=has_thumbnail,
        has_g9111=has_g9111,
        has_g28=has_g28,
        has_nozzle_heat=has_nozzle_heat,
        has_bed_heat=has_bed_heat,
        valid=not errors,
        errors=errors,
        warnings=warnings,
    )


def slice_stl(
    stl_path: Path,
    output_dir: Path,
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
    max_nozzle_temp_c: int | None = None,
    *,
    printer: str = "kobra3",
    material: str = "tpu",
    filament_preset: str | None = None,
    process_preset: str | None = None,
    filament_color: str = DEFAULT_FILAMENT_COLOR,
    export_3mf: bool = False,
    copy_gcode: Path | None = None,
) -> dict[str, Any]:
    """Validate and slice an STL to G-code without initiating a printer job."""
    profile = resolve_printer_profile(printer)
    mat = material.strip().lower()
    resolved_process = process_preset or profile.default_process_preset
    resolved_filament = _resolve_filament_preset(profile, mat, filament_preset)
    ceiling_c = (
        max_nozzle_temp_c
        if max_nozzle_temp_c is not None
        else MATERIAL_DEFAULT_CEILINGS_C.get(mat, TPU_NOZZLE_CEILING_C)
    )

    stl_resolved = stl_path.resolve()
    validation = validate_stl(stl_resolved, printer=profile.key)
    if not validation.fits_build_volume:
        raise ValueError(
            f"STL bounds {validation.bounds_mm} exceed {profile.printer_model} volume "
            f"{profile.build_volume_mm}"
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
        printer=profile.key,
        material=mat,
        filament_preset=filament_preset,
        process_preset=process_preset,
        filament_color=filament_color,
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
    ]
    if export_3mf:
        cmd.extend(["--export-3mf", f"{stl_resolved.stem}_{profile.key}.3mf"])
    cmd.append(str(stl_resolved))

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
    gcode_validation = validate_gcode_for_printer(gcode_path, printer=profile.key)
    exceeds_ceiling = [temp for temp in metrics.nozzle_temps_c if temp > ceiling_c]
    report: dict[str, Any] = {
        "printer": profile.machine_preset,
        "printer_key": profile.key,
        "gcode_flavor": profile.gcode_flavor,
        "process": resolved_process,
        "filament": resolved_filament,
        "material": mat,
        "max_volumetric_speed_mm3_s": (
            TPU_MAX_VOLUMETRIC_SPEED_MM3_S if mat == "tpu" and filament_preset is None else None
        ),
        "thermal_ceiling_c": ceiling_c,
        "exceeds_thermal_ceiling": bool(exceeds_ceiling),
        "stl_validation": asdict(validation),
        "gcode_validation": asdict(gcode_validation),
        "slice_metrics": asdict(metrics),
        "cli_command": cmd,
        "automated_printing": False,
    }

    if exceeds_ceiling:
        (out_resolved / "slice_report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        label = "TPU thermal ceiling" if mat == "tpu" else f"{mat.upper()} thermal ceiling"
        raise RuntimeError(f"Exported G-code exceeds {label} ({ceiling_c} C): {exceeds_ceiling}")

    if not gcode_validation.valid:
        (out_resolved / "slice_report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        raise RuntimeError(
            f"Exported G-code failed {profile.printer_model} Error 10133 preflight: "
            + "; ".join(gcode_validation.errors)
        )

    if copy_gcode is not None:
        dest = copy_gcode.resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(gcode_path, dest)
        report["copied_gcode_path"] = str(dest)

    (out_resolved / "slice_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Anycubic Kobra 3 / Kobra 2 Neo headless slicing and Error 10133 preflight"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    verify = sub.add_parser("verify-stl", help="Validate STL bounds and manifoldness")
    verify.add_argument("stl", type=Path)
    verify.add_argument("--printer", default="kobra3", choices=sorted(PRINTER_PROFILES))

    val_gcode = sub.add_parser(
        "validate-gcode", help="Check a G-code file for Anycubic Error 10133 compatibility"
    )
    val_gcode.add_argument("gcode", type=Path)
    val_gcode.add_argument("--printer", default="kobra3", choices=sorted(PRINTER_PROFILES))

    preset = sub.add_parser("build-preset", help="Build flattened Anycubic presets")
    preset.add_argument("--output-dir", type=Path, required=True)
    preset.add_argument("--printer", default="kobra3", choices=sorted(PRINTER_PROFILES))
    preset.add_argument("--material", default="tpu")
    preset.add_argument("--filament-preset", default=None)
    preset.add_argument("--process-preset", default=None)
    preset.add_argument("--filament-color", default=DEFAULT_FILAMENT_COLOR)
    preset.add_argument("--appdata", type=Path, default=None)
    preset.add_argument("--exe", type=Path, default=None)

    slicing = sub.add_parser("slice", help="Validate and slice an STL without printing")
    slicing.add_argument("stl", type=Path)
    slicing.add_argument("--output-dir", type=Path, required=True)
    slicing.add_argument("--printer", default="kobra3", choices=sorted(PRINTER_PROFILES))
    slicing.add_argument("--material", default="tpu")
    slicing.add_argument("--filament-preset", default=None)
    slicing.add_argument("--process-preset", default=None)
    slicing.add_argument("--filament-color", default=DEFAULT_FILAMENT_COLOR)
    slicing.add_argument("--max-nozzle-temp", type=int, default=None)
    slicing.add_argument("--export-3mf", action="store_true")
    slicing.add_argument("--copy-gcode", type=Path, default=None)
    slicing.add_argument("--appdata", type=Path, default=None)
    slicing.add_argument("--exe", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the Anycubic slicing and validation workflow."""
    args = build_parser().parse_args(argv)
    if args.command == "verify-stl":
        result = validate_stl(args.stl, printer=args.printer)
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.fits_build_volume else 2
    if args.command == "validate-gcode":
        result = validate_gcode_for_printer(args.gcode, printer=args.printer)
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.valid else 2
    if args.command == "build-preset":
        machine, process, filament = build_flattened_preset_bundle(
            args.output_dir,
            appdata_dir=args.appdata,
            exe_path=args.exe,
            printer=args.printer,
            material=args.material,
            filament_preset=args.filament_preset,
            process_preset=args.process_preset,
            filament_color=args.filament_color,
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
        printer=args.printer,
        material=args.material,
        filament_preset=args.filament_preset,
        process_preset=args.process_preset,
        filament_color=args.filament_color,
        export_3mf=args.export_3mf,
        copy_gcode=args.copy_gcode,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
