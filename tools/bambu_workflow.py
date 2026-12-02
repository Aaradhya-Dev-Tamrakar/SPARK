"""Bambu Lab A1 + Anycubic TPU 95A CAD/STL validation and Bambu Studio CLI workflow.

Supports inspecting local Bambu Studio configuration, validating binary/ASCII STL
meshes against Bambu Lab A1 build-volume and manifold constraints, resolving and
installing custom Anycubic TPU 95A Black (200-230 C) filament presets, running
headless Bambu Studio CLI slicing into an isolated output directory, and opening
the resulting .3mf project in Bambu Studio for manual Print plate confirmation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

A1_BUILD_VOLUME_MM: tuple[float, float, float] = (256.0, 256.0, 256.0)
DEFAULT_MACHINE_PRESET = "Bambu Lab A1 0.4 nozzle"
TPU_SAFE_MACHINE_PRESET = "Bambu Lab A1 0.4 nozzle - TPU Safe (225C)"
TPU_NOZZLE_CEILING_C = 230
DEFAULT_PROCESS_PRESETS: dict[str, str] = {
    "standard": "0.20mm Standard @BBL A1",
    "strength": "0.20mm Strength @BBL A1",
}
DEFAULT_FILAMENT_BASE = "Generic TPU @BBL A1"
CUSTOM_FILAMENT_NAME = "Anycubic TPU 95A Black (SP-0005) @BBL A1"
DEFAULT_BED_TYPE = "Textured PEI Plate"

# Locked spool rating: Anycubic TPU 95A Black (AHTPBK-101 / SP-0005, 1.75 mm, 200-230 C).
# Stock Generic TPU @BBL A1 inherits 240 C from fdm_filament_tpu; override to 220/225 C.
ANYCUBIC_TPU_95A_OVERRIDES: dict[str, Any] = {
    "filament_settings_id": [CUSTOM_FILAMENT_NAME],
    "nozzle_temperature": ["220"],
    "nozzle_temperature_initial_layer": ["225"],
    "nozzle_temperature_range_low": ["200"],
    "nozzle_temperature_range_high": ["230"],
    "hot_plate_temp": ["45"],
    "hot_plate_temp_initial_layer": ["45"],
    "textured_plate_temp": ["45"],
    "textured_plate_temp_initial_layer": ["45"],
    "filament_max_volumetric_speed": ["3.2"],
    "filament_retraction_length": ["0.4"],
    "filament_density": ["1.22"],
    "default_filament_colour": ["#1A1A1A"],
    "compatible_printers": [
        "Bambu Lab A1 0.4 nozzle",
        TPU_SAFE_MACHINE_PRESET,
        "Bambu Lab A1 0.6 nozzle",
        "Bambu Lab A1 0.8 nozzle",
    ],
}


@dataclass(frozen=True)
class StlValidationResult:
    """Validation metrics for an STL mesh against slicer and A1 bounds."""

    path: str
    format: str
    triangle_count: int
    bounds_mm: dict[str, float]
    min_coords_mm: list[float]
    max_coords_mm: list[float]
    fits_build_volume: bool
    is_watertight_manifold: bool
    degenerate_triangles: int


@dataclass(frozen=True)
class SliceMetrics:
    """Parsed slicing estimates and thermal checks extracted from a .3mf archive."""

    threemf_path: str
    prediction_seconds: int | None
    prediction_formatted: str | None
    weight_grams: float | None
    filament_meters: float | None
    layer_count: int | None
    support_used: bool | None
    nozzle_temps_c: list[int]
    bed_temps_c: list[int]


def default_bambu_exe() -> Path | None:
    """Locate the Bambu Studio executable on Windows or via BAMBU_STUDIO_EXE."""
    env_exe = os.environ.get("BAMBU_STUDIO_EXE")
    candidates: list[Path] = []
    if env_exe:
        candidates.append(Path(env_exe))
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    candidates.extend(
        [
            Path(program_files) / "Bambu Studio" / "bambu-studio.exe",
            Path(program_files_x86) / "Bambu Studio" / "bambu-studio.exe",
        ]
    )
    if local_appdata:
        candidates.append(Path(local_appdata) / "Programs" / "Bambu Studio" / "bambu-studio.exe")
    for path in candidates:
        if path.is_file():
            return path
    return None


def default_bambu_appdata() -> Path:
    """Return the Bambu Studio AppData directory (supports BAMBU_STUDIO_APPDATA override)."""
    override = os.environ.get("BAMBU_STUDIO_APPDATA")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "BambuStudio"
    return Path.home() / "AppData" / "Roaming" / "BambuStudio"


def load_bambu_conf(conf_path: Path) -> dict[str, Any]:
    """Parse BambuStudio.conf safely by stripping trailing '# MD5 checksum' comment lines."""
    raw_lines = conf_path.read_text(encoding="utf-8").splitlines()
    cleaned = "\n".join(line for line in raw_lines if not line.lstrip().startswith("#"))
    data: dict[str, Any] = json.loads(cleaned)
    return data


def inspect_environment(
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
) -> dict[str, Any]:
    """Inspect local Bambu Studio installation, active presets, and TPU readiness."""
    appdata = appdata_dir or default_bambu_appdata()
    exe = exe_path or default_bambu_exe()
    conf_path = appdata / "BambuStudio.conf"
    conf: dict[str, Any] = {}
    if conf_path.is_file():
        conf = load_bambu_conf(conf_path)

    app_section = conf.get("app", {})
    presets_section = conf.get("presets", {})
    filaments = presets_section.get("filaments", [])
    preset_folder = str(app_section.get("preset_folder", "default"))
    user_filament_dir = appdata / "user" / preset_folder / "filament"
    user_machine_dir = appdata / "user" / preset_folder / "machine"
    custom_preset_path = user_filament_dir / f"{CUSTOM_FILAMENT_NAME}.json"
    tpu_safe_machine_path = user_machine_dir / f"{TPU_SAFE_MACHINE_PRESET}.json"

    warnings: list[str] = []
    if not exe or not exe.is_file():
        warnings.append("bambu-studio.exe not found; set BAMBU_STUDIO_EXE or pass --exe.")
    if filaments and not any("TPU" in str(f).upper() for f in filaments):
        warnings.append(
            f"Saved BambuStudio.conf filament is non-TPU ({filaments}); "
            "override via CLI presets or select Anycubic TPU 95A in Prepare."
        )
    if not custom_preset_path.is_file():
        warnings.append(
            f"Custom preset '{CUSTOM_FILAMENT_NAME}' not yet installed in {user_filament_dir}."
        )
    if not tpu_safe_machine_path.is_file():
        warnings.append(
            f"TPU-safe machine preset '{TPU_SAFE_MACHINE_PRESET}' not yet installed in {user_machine_dir}."
        )

    return {
        "bambu_exe": str(exe) if exe else None,
        "appdata_dir": str(appdata),
        "conf_exists": conf_path.is_file(),
        "version": app_section.get("version"),
        "region": app_section.get("region"),
        "preset_folder": preset_folder,
        "configured_machine": presets_section.get("machine"),
        "configured_process": presets_section.get("process"),
        "configured_filaments": filaments,
        "custom_tpu_preset_installed": custom_preset_path.is_file(),
        "custom_tpu_preset_path": str(custom_preset_path),
        "tpu_safe_machine_installed": tpu_safe_machine_path.is_file(),
        "tpu_safe_machine_path": str(tpu_safe_machine_path),
        "warnings": warnings,
    }


def _find_preset_file(name_or_path: str | Path, category: str, search_dirs: list[Path]) -> Path:
    """Resolve a preset name or explicit file path across candidate preset directories."""
    candidate = Path(name_or_path)
    if candidate.is_file():
        return candidate
    filename = name_or_path if str(name_or_path).endswith(".json") else f"{name_or_path}.json"
    for base in search_dirs:
        direct = base / category / filename
        if direct.is_file():
            return direct
        matches = list((base / category).rglob(filename)) if (base / category).is_dir() else []
        if matches:
            return matches[0]
    raise FileNotFoundError(
        f"Preset '{name_or_path}' not found in category '{category}' under {search_dirs}"
    )


def resolve_preset_chain(
    preset_name_or_path: str | Path,
    category: str,
    system_dir: Path,
    user_dir: Path | None = None,
    overrides: dict[str, Any] | None = None,
    _visited: set[Path] | None = None,
) -> dict[str, Any]:
    """Flatten Bambu Studio preset inheritance ('inherits' + 'include') into a standalone dict."""
    if category not in {"machine", "process", "filament"}:
        raise ValueError(f"Unsupported preset category: {category}")

    search_dirs: list[Path] = []
    if user_dir is not None:
        search_dirs.append(user_dir)
    search_dirs.append(system_dir)

    target_file = _find_preset_file(preset_name_or_path, category, search_dirs).resolve()
    visited = set() if _visited is None else set(_visited)
    if target_file in visited:
        raise ValueError(f"Cyclic preset inheritance detected at {target_file}")
    visited.add(target_file)

    data: dict[str, Any] = json.loads(target_file.read_text(encoding="utf-8"))
    merged: dict[str, Any] = {}

    parent_name = data.get("inherits")
    if parent_name:
        merged.update(
            resolve_preset_chain(
                parent_name,
                category=category,
                system_dir=system_dir,
                user_dir=user_dir,
                overrides=None,
                _visited=visited,
            )
        )

    for include_name in data.get("include", []):
        include_file = _find_preset_file(include_name, category, search_dirs).resolve()
        include_data = json.loads(include_file.read_text(encoding="utf-8"))
        for key, value in include_data.items():
            if key not in {"type", "name", "from", "instantiation", "inherits", "include"}:
                merged[key] = value

    for key, value in data.items():
        if key not in {"inherits", "include", "instantiation"}:
            merged[key] = value

    if overrides:
        merged.update(overrides)

    merged.setdefault("type", category)
    merged["instantiation"] = "true"
    return merged


def install_user_filament_preset(
    appdata_dir: Path | None = None,
    preset_name: str = CUSTOM_FILAMENT_NAME,
    base_preset: str = DEFAULT_FILAMENT_BASE,
    overrides: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Install a GUI-selectable User filament preset (.json + .info) into Bambu Studio AppData."""
    appdata = appdata_dir or default_bambu_appdata()
    conf_path = appdata / "BambuStudio.conf"
    preset_folder = "default"
    version = "2.6.0.5"
    user_id = "default"
    if conf_path.is_file():
        conf = load_bambu_conf(conf_path)
        app_section = conf.get("app", {})
        preset_folder = str(app_section.get("preset_folder", "default"))
        user_id = preset_folder

    filament_dir = appdata / "user" / preset_folder / "filament"
    filament_dir.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "filament_extruder_variant": ["Direct Drive Standard"],
        "filament_settings_id": [preset_name],
        "from": "User",
        "inherits": base_preset,
        "name": preset_name,
        "version": version,
    }
    applied = ANYCUBIC_TPU_95A_OVERRIDES if overrides is None else overrides
    payload.update(applied)

    json_path = filament_dir / f"{preset_name}.json"
    info_path = filament_dir / f"{preset_name}.info"
    json_path.write_text(json.dumps(payload, indent=4) + "\n", encoding="utf-8")

    digest = hashlib.sha256(preset_name.encode("utf-8")).hexdigest()[:14].upper()
    info_content = "\n".join(
        [
            "sync_info = ",
            f"user_id = {user_id}",
            f"setting_id = PFUS{digest}",
            "base_id = GFSU99_01",
            f"updated_time = {int(time.time())}",
            "",
        ]
    )
    info_path.write_text(info_content, encoding="utf-8")
    return json_path, info_path


def build_tpu_safe_start_gcode(base_start_gcode: str) -> str:
    """Cap Bambu A1 startup flush/purge temperatures to initial-layer filament temp."""
    target_expr = "{nozzle_temperature_initial_layer[initial_extruder]}"
    updated = base_start_gcode
    updated = re.sub(
        r"\b(M104|M109)\s+S250\b",
        rf"\1 S{target_expr}",
        updated,
    )
    updated = updated.replace(
        "T{flush_temperatures[initial_no_support_extruder]}",
        f"T{target_expr}",
    )
    updated = updated.replace(
        "M109 S{flush_temperatures[initial_no_support_extruder]} H300",
        f"M109 S{target_expr} H300",
    )
    return updated


def install_user_machine_preset(
    appdata_dir: Path | None = None,
    preset_name: str = TPU_SAFE_MACHINE_PRESET,
    base_preset: str = DEFAULT_MACHINE_PRESET,
) -> tuple[Path, Path]:
    """Install a GUI-selectable TPU-safe A1 machine preset (.json + .info) capping startup purge."""
    appdata = appdata_dir or default_bambu_appdata()
    conf_path = appdata / "BambuStudio.conf"
    preset_folder = "default"
    version = "02.09.02.62"
    user_id = "default"
    if conf_path.is_file():
        conf = load_bambu_conf(conf_path)
        app_section = conf.get("app", {})
        preset_folder = str(app_section.get("preset_folder", "default"))
        version = str(app_section.get("version", version))
        user_id = preset_folder

    system_dir = appdata / "system" / "BBL"
    base_resolved = resolve_preset_chain(base_preset, "machine", system_dir)
    safe_start_gcode = build_tpu_safe_start_gcode(str(base_resolved.get("machine_start_gcode", "")))

    machine_dir = appdata / "user" / preset_folder / "machine"
    machine_dir.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "type": "machine",
        "from": "User",
        "inherits": base_preset,
        "instantiation": "true",
        "name": preset_name,
        "printer_settings_id": preset_name,
        "version": version,
        "machine_start_gcode": safe_start_gcode,
    }
    json_path = machine_dir / f"{preset_name}.json"
    info_path = machine_dir / f"{preset_name}.info"
    json_path.write_text(json.dumps(payload, indent=4) + "\n", encoding="utf-8")

    digest = hashlib.sha256(preset_name.encode("utf-8")).hexdigest()[:14].upper()
    info_content = "\n".join(
        [
            "sync_info = ",
            f"user_id = {user_id}",
            f"setting_id = PMUS{digest}",
            "base_id = GM030",
            f"updated_time = {int(time.time())}",
            "",
        ]
    )
    info_path.write_text(info_content, encoding="utf-8")
    return json_path, info_path


def _quantize_vertex(v: tuple[float, float, float]) -> tuple[int, int, int]:
    """Quantize vertex coordinates to 0.01 micron grid for manifold edge matching."""
    return (round(v[0] * 100000), round(v[1] * 100000), round(v[2] * 100000))


def _parse_binary_stl(raw: bytes) -> list[tuple[tuple[float, float, float], ...]]:
    """Parse triangles from a binary STL buffer."""
    tri_count = struct.unpack("<I", raw[80:84])[0]
    expected_size = 84 + tri_count * 50
    if len(raw) < expected_size:
        raise ValueError(f"Truncated binary STL: expected {expected_size} bytes, got {len(raw)}")
    triangles: list[tuple[tuple[float, float, float], ...]] = []
    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", raw, offset)
        v1 = (vals[3], vals[4], vals[5])
        v2 = (vals[6], vals[7], vals[8])
        v3 = (vals[9], vals[10], vals[11])
        triangles.append((v1, v2, v3))
        offset += 50
    return triangles


def _parse_ascii_stl(text: str) -> list[tuple[tuple[float, float, float], ...]]:
    """Parse triangles from an ASCII STL string."""
    vertex_re = re.compile(
        r"vertex\s+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
        r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
        r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)"
    )
    verts = [
        (float(m.group(1)), float(m.group(2)), float(m.group(3))) for m in vertex_re.finditer(text)
    ]
    if len(verts) % 3 != 0:
        raise ValueError(f"Invalid ASCII STL vertex count: {len(verts)}")
    return [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts), 3)]


def validate_stl(
    stl_path: Path,
    build_volume_mm: tuple[float, float, float] = A1_BUILD_VOLUME_MM,
) -> StlValidationResult:
    """Validate STL bounds, A1 build-volume fit, and closed-manifold edge pairing."""
    raw = stl_path.read_bytes()
    if len(raw) < 84:
        stl_format = "ascii"
        triangles = _parse_ascii_stl(raw.decode("utf-8", errors="replace"))
    else:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        is_binary_size = len(raw) == 84 + tri_count * 50
        starts_solid = raw[:5].lower() == b"solid"
        if starts_solid and not is_binary_size:
            stl_format = "ascii"
            triangles = _parse_ascii_stl(raw.decode("utf-8", errors="replace"))
        else:
            stl_format = "binary"
            triangles = _parse_binary_stl(raw)

    if not triangles:
        raise ValueError(f"STL contains zero triangles: {stl_path}")

    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    edge_counts: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    degenerate = 0

    for v1, v2, v3 in triangles:
        for vx, vy, vz in (v1, v2, v3):
            min_x, max_x = min(min_x, vx), max(max_x, vx)
            min_y, max_y = min(min_y, vy), max(max_y, vy)
            min_z, max_z = min(min_z, vz), max(max_z, vz)
        q1, q2, q3 = _quantize_vertex(v1), _quantize_vertex(v2), _quantize_vertex(v3)
        if q1 == q2 or q2 == q3 or q1 == q3:
            degenerate += 1
            continue
        for a, b in ((q1, q2), (q2, q3), (q3, q1)):
            edge = (a, b) if a <= b else (b, a)
            edge_counts[edge] += 1

    size_x = round(max_x - min_x, 4)
    size_y = round(max_y - min_y, 4)
    size_z = round(max_z - min_z, 4)
    fits = (
        size_x <= build_volume_mm[0]
        and size_y <= build_volume_mm[1]
        and size_z <= build_volume_mm[2]
    )
    watertight = bool(edge_counts) and all(count == 2 for count in edge_counts.values())

    return StlValidationResult(
        path=str(stl_path),
        format=stl_format,
        triangle_count=len(triangles),
        bounds_mm={"x": size_x, "y": size_y, "z": size_z},
        min_coords_mm=[round(min_x, 4), round(min_y, 4), round(min_z, 4)],
        max_coords_mm=[round(max_x, 4), round(max_y, 4), round(max_z, 4)],
        fits_build_volume=fits,
        is_watertight_manifold=watertight,
        degenerate_triangles=degenerate,
    )


def _format_seconds(seconds: int | None) -> str | None:
    """Format integer seconds into human-readable Hh Mm Ss."""
    if seconds is None:
        return None
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def parse_slice_info_from_3mf(threemf_path: Path) -> SliceMetrics:
    """Extract slice estimates, layer count, and G-code nozzle/bed temps from a .3mf ZIP."""
    prediction: int | None = None
    weight: float | None = None
    used_m: float | None = None
    layer_count: int | None = None
    support_used: bool | None = None
    nozzle_temps: list[int] = []
    bed_temps: list[int] = []

    with zipfile.ZipFile(threemf_path, "r") as zf:
        names = set(zf.namelist())
        if "Metadata/slice_info.config" in names:
            xml_bytes = zf.read("Metadata/slice_info.config")
            root = ET.fromstring(xml_bytes)
            for meta in root.findall(".//plate/metadata"):
                key = meta.attrib.get("key", "")
                val = meta.attrib.get("value", "")
                if key == "prediction" and val:
                    prediction = int(float(val))
                elif key == "weight" and val:
                    weight = float(val)
                elif key == "support_used" and val:
                    support_used = val.lower() in {"1", "true", "yes"}
            for fil in root.findall(".//plate/filament"):
                if fil.attrib.get("used_m"):
                    used_m = float(fil.attrib["used_m"])
                if weight is None and fil.attrib.get("used_g"):
                    weight = float(fil.attrib["used_g"])

        gcode_names = sorted(
            n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode")
        )
        for gname in gcode_names:
            gcode_text = zf.read(gname).decode("utf-8", errors="replace")
            if layer_count is None:
                m_layers = re.search(r";\s*total layer number:\s*(\d+)", gcode_text)
                if m_layers:
                    layer_count = int(m_layers.group(1))
            if weight is None:
                m_weight = re.search(r";\s*total filament weight \[g\]\s*:\s*([\d.]+)", gcode_text)
                if m_weight:
                    weight = float(m_weight.group(1))
            if used_m is None:
                m_len = re.search(r";\s*total filament length \[mm\]\s*:\s*([\d.]+)", gcode_text)
                if m_len:
                    used_m = round(float(m_len.group(1)) / 1000.0, 4)
            for line in gcode_text.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith(";"):
                    continue
                m_nozzle = re.match(
                    r"^(?:M104|M109)\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)",
                    stripped,
                )
                if m_nozzle:
                    temp = int(round(float(m_nozzle.group(1))))
                    if temp > 0 and temp not in nozzle_temps:
                        nozzle_temps.append(temp)
                    continue
                m_bed = re.match(
                    r"^(?:M140|M190)\s+(?:[A-Z]\d*\s+)*S(\d+(?:\.\d+)?)",
                    stripped,
                )
                if m_bed:
                    temp = int(round(float(m_bed.group(1))))
                    if temp > 0 and temp not in bed_temps:
                        bed_temps.append(temp)

    return SliceMetrics(
        threemf_path=str(threemf_path),
        prediction_seconds=prediction,
        prediction_formatted=_format_seconds(prediction),
        weight_grams=weight,
        filament_meters=used_m,
        layer_count=layer_count,
        support_used=support_used,
        nozzle_temps_c=nozzle_temps,
        bed_temps_c=bed_temps,
    )


def build_flattened_preset_bundle(
    output_dir: Path,
    appdata_dir: Path | None = None,
    machine_preset: str = DEFAULT_MACHINE_PRESET,
    process_preset: str = DEFAULT_PROCESS_PRESETS["standard"],
    filament_preset: str = DEFAULT_FILAMENT_BASE,
    filament_overrides: dict[str, Any] | None = None,
    process_overrides: dict[str, Any] | None = None,
    bed_type: str = DEFAULT_BED_TYPE,
    tpu_safe_machine: bool = True,
) -> tuple[Path, Path, Path]:
    """Write flattened machine, process, and filament JSON files for Bambu Studio CLI."""
    appdata = appdata_dir or default_bambu_appdata()
    system_dir = appdata / "system" / "BBL"
    conf_path = appdata / "BambuStudio.conf"
    user_dir: Path | None = None
    if conf_path.is_file():
        preset_folder = str(
            load_bambu_conf(conf_path).get("app", {}).get("preset_folder", "default")
        )
        candidate_user = appdata / "user" / preset_folder
        if candidate_user.is_dir():
            user_dir = candidate_user

    presets_dir = output_dir / "presets"
    presets_dir.mkdir(parents=True, exist_ok=True)

    machine_data = resolve_preset_chain(machine_preset, "machine", system_dir, user_dir=user_dir)
    if tpu_safe_machine and machine_data.get("machine_start_gcode"):
        machine_data["machine_start_gcode"] = build_tpu_safe_start_gcode(
            str(machine_data["machine_start_gcode"])
        )

    merged_process_overrides: dict[str, Any] = {"curr_bed_type": bed_type}
    if process_overrides:
        merged_process_overrides.update(process_overrides)
    process_data = resolve_preset_chain(
        process_preset,
        "process",
        system_dir,
        user_dir=user_dir,
        overrides=merged_process_overrides,
    )
    applied_overrides = (
        ANYCUBIC_TPU_95A_OVERRIDES if filament_overrides is None else filament_overrides
    )
    filament_data = resolve_preset_chain(
        filament_preset,
        "filament",
        system_dir,
        user_dir=user_dir,
        overrides=applied_overrides,
    )

    machine_path = presets_dir / "machine.json"
    process_path = presets_dir / "process.json"
    filament_path = presets_dir / "filament.json"
    machine_path.write_text(json.dumps(machine_data, indent=2) + "\n", encoding="utf-8")
    process_path.write_text(json.dumps(process_data, indent=2) + "\n", encoding="utf-8")
    filament_path.write_text(json.dumps(filament_data, indent=2) + "\n", encoding="utf-8")
    return machine_path, process_path, filament_path


def slice_stl(
    stl_path: Path,
    output_dir: Path,
    process_variant: str = "standard",
    appdata_dir: Path | None = None,
    exe_path: Path | None = None,
    orient: bool = False,
    debug_level: int = 2,
    wall_loops: int | None = None,
    tpu_safe_machine: bool = True,
    max_nozzle_temp_c: int = TPU_NOZZLE_CEILING_C,
) -> dict[str, Any]:
    """Validate an STL, slice it via Bambu Studio CLI for A1 + Anycubic TPU 95A, and save slice_report.json."""
    stl_resolved = stl_path.resolve()
    validation = validate_stl(stl_resolved)
    if not validation.fits_build_volume:
        raise ValueError(
            f"STL bounds {validation.bounds_mm} exceed Bambu Lab A1 volume {A1_BUILD_VOLUME_MM}"
        )

    exe = exe_path or default_bambu_exe()
    if not exe or not exe.is_file():
        raise FileNotFoundError("bambu-studio.exe not found; pass --exe or set BAMBU_STUDIO_EXE")

    out_resolved = output_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    process_preset = DEFAULT_PROCESS_PRESETS.get(process_variant, process_variant)
    process_overrides = {"wall_loops": str(wall_loops)} if wall_loops is not None else None
    machine_json, process_json, filament_json = build_flattened_preset_bundle(
        out_resolved,
        appdata_dir=appdata_dir,
        process_preset=process_preset,
        process_overrides=process_overrides,
        tpu_safe_machine=tpu_safe_machine,
    )

    threemf_path = out_resolved / f"{stl_resolved.stem}.3mf"
    cmd: list[str] = [
        str(exe),
        "--load-settings",
        f"{machine_json};{process_json}",
        "--load-filaments",
        str(filament_json),
    ]
    if orient:
        cmd.append("--orient")
    cmd.extend(
        [
            "--slice",
            "0",
            "--debug",
            str(debug_level),
            "--outputdir",
            str(out_resolved),
            "--export-3mf",
            threemf_path.name,
            str(stl_resolved),
        ]
    )

    proc = subprocess.run(
        cmd,
        cwd=str(out_resolved),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Bambu Studio CLI failed (exit={proc.returncode}):\n"
            f"CMD: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    if not threemf_path.is_file():
        raise FileNotFoundError(
            f"Bambu Studio CLI returned 0 but did not write expected .3mf: {threemf_path}"
        )

    metrics = parse_slice_info_from_3mf(threemf_path)
    exceeds_ceiling = [t for t in metrics.nozzle_temps_c if t > max_nozzle_temp_c]
    report = {
        "printer": TPU_SAFE_MACHINE_PRESET if tpu_safe_machine else DEFAULT_MACHINE_PRESET,
        "process": process_preset,
        "wall_loops_override": wall_loops,
        "filament": CUSTOM_FILAMENT_NAME,
        "thermal_ceiling_c": max_nozzle_temp_c,
        "exceeds_thermal_ceiling": bool(exceeds_ceiling),
        "stl_validation": asdict(validation),
        "slice_metrics": asdict(metrics),
        "cli_command": cmd,
    }
    report_path = out_resolved / "slice_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if exceeds_ceiling:
        raise RuntimeError(
            f"Exported G-code exceeds TPU thermal ceiling ({max_nozzle_temp_c} C): {exceeds_ceiling}"
        )
    return report


def open_in_bambu_studio(target_path: Path, exe_path: Path | None = None) -> int:
    """Open a .3mf or .stl file in Bambu Studio GUI without auto-starting any print."""
    exe = exe_path or default_bambu_exe()
    if not exe or not exe.is_file():
        raise FileNotFoundError("bambu-studio.exe not found; pass --exe or set BAMBU_STUDIO_EXE")
    resolved = target_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Target file does not exist: {resolved}")
    proc = subprocess.Popen([str(exe), str(resolved)])
    return proc.pid


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for tools/bambu_workflow.py."""
    parser = argparse.ArgumentParser(
        description="Bambu Lab A1 + Anycubic TPU 95A CAD/STL slicing workflow"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect local Bambu Studio installation & config")
    p_inspect.add_argument("--appdata", type=Path, default=None)

    p_verify = sub.add_parser("verify-stl", help="Validate STL bounds and manifold watertightness")
    p_verify.add_argument("stl", type=Path)

    p_preset = sub.add_parser("build-preset", help="Build flattened A1 + Anycubic TPU 95A JSONs")
    p_preset.add_argument("--output-dir", type=Path, required=True)
    p_preset.add_argument("--process", default="standard", choices=["standard", "strength"])
    p_preset.add_argument(
        "--install-user-preset",
        action="store_true",
        help="Also install Anycubic TPU 95A Black (SP-0005) preset into Bambu Studio User folder",
    )
    p_preset.add_argument("--appdata", type=Path, default=None)

    p_slice = sub.add_parser("slice", help="Validate and slice an STL headlessly with Bambu Studio")
    p_slice.add_argument("stl", type=Path)
    p_slice.add_argument("--output-dir", type=Path, required=True)
    p_slice.add_argument("--process", default="standard")
    p_slice.add_argument("--wall-loops", type=int, default=None)
    p_slice.add_argument("--no-tpu-safe-machine", action="store_true")
    p_slice.add_argument("--max-nozzle-temp", type=int, default=TPU_NOZZLE_CEILING_C)
    p_slice.add_argument("--orient", action="store_true")
    p_slice.add_argument("--open", action="store_true", help="Open exported .3mf in Bambu Studio")
    p_slice.add_argument("--appdata", type=Path, default=None)
    p_slice.add_argument("--exe", type=Path, default=None)

    p_open = sub.add_parser("open", help="Open a .3mf or .stl in Bambu Studio for manual review")
    p_open.add_argument("target", type=Path)
    p_open.add_argument("--exe", type=Path, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for the SPARK Bambu Lab A1 TPU workflow."""
    args = build_parser().parse_args(argv)
    if args.command == "inspect":
        print(json.dumps(inspect_environment(appdata_dir=args.appdata), indent=2))
        return 0
    if args.command == "verify-stl":
        res = validate_stl(args.stl)
        print(json.dumps(asdict(res), indent=2))
        return 0 if res.fits_build_volume else 2
    if args.command == "build-preset":
        installed: list[str] = []
        if args.install_user_preset:
            j_path, i_path = install_user_filament_preset(appdata_dir=args.appdata)
            mj_path, mi_path = install_user_machine_preset(appdata_dir=args.appdata)
            installed = [str(j_path), str(i_path), str(mj_path), str(mi_path)]
        m, p, f = build_flattened_preset_bundle(
            args.output_dir,
            appdata_dir=args.appdata,
            process_preset=DEFAULT_PROCESS_PRESETS[args.process],
        )
        print(
            json.dumps(
                {
                    "machine_json": str(m),
                    "process_json": str(p),
                    "filament_json": str(f),
                    "installed_user_preset": installed,
                },
                indent=2,
            )
        )
        return 0
    if args.command == "slice":
        report = slice_stl(
            args.stl,
            args.output_dir,
            process_variant=args.process,
            appdata_dir=args.appdata,
            exe_path=args.exe,
            orient=args.orient,
            wall_loops=args.wall_loops,
            tpu_safe_machine=not args.no_tpu_safe_machine,
            max_nozzle_temp_c=args.max_nozzle_temp,
        )
        print(json.dumps(report, indent=2))
        if args.open:
            pid = open_in_bambu_studio(
                Path(report["slice_metrics"]["threemf_path"]), exe_path=args.exe
            )
            print(f"Opened in Bambu Studio (PID {pid}) for manual review.")
        return 0
    if args.command == "open":
        pid = open_in_bambu_studio(args.target, exe_path=args.exe)
        print(json.dumps({"opened": str(args.target.resolve()), "pid": pid}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
