"""Parametric Build123d master for SPARK shared-core-prototype-v02 forearm carrier.

Matches the v02 reference geometry (94 x 49 x 5.7 mm, 1 solid, 40 faces,
~15,359.357 mm^3) and enforces explicit geometric failure-mode invariants
that catch the silent "no errors != correct" bugs documented in #43 / #59:
  - plate_w=60: strap slots collide with dock screw holes.
  - curve_r=40: curved band shrinks width and slots gouge the curved walls.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from build123d import (
    Axis,
    Box,
    Cylinder,
    Location,
    RectangleRounded,
    Solid,
    chamfer,
    export_step,
    export_stl,
    extrude,
    fillet,
)

DEFAULT_PARAMS: dict[str, float | None] = {
    "plate_w": 94.0,
    "plate_l": 49.0,
    "plate_t": 3.5,
    "corner_r": 5.0,
    "slot_w": 3.5,
    "slot_l": 33.0,
    "slot_r": 1.5,
    "slot_edge_offset": 6.0,
    "peg_d": 4.8,
    "peg_h": 2.2,
    "peg_chamfer": 0.4,
    "peg_xy": 18.0,
    "screw_d": 2.9,
    "screw_x": 21.0,
    "min_slot_screw_wall_mm": 2.0,
    "curve_r": None,
}


def parse_overrides(raw_overrides: list[str]) -> dict[str, float | None]:
    params = dict(DEFAULT_PARAMS)
    for item in raw_overrides:
        if "=" not in item:
            raise ValueError(f"Override must be key=value, got: {item}")
        key, val = item.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key not in params:
            raise ValueError(f"Unknown parameter '{key}'. Valid: {sorted(params)}")
        if val.lower() in ("none", "null", ""):
            params[key] = None
        else:
            params[key] = float(val)
    return params


def _slot_prism(w: float, length: float, r: float, height: float, z0: float, x: float) -> Solid:
    sk = RectangleRounded(w, length, r)
    s = extrude(sk, amount=height)
    return s.move(Location((x, 0.0, z0)))


def _peg_solid(x: float, y: float, z0: float, radius: float, height: float, ch: float) -> Solid:
    c = Cylinder(radius, height).move(Location((x, y, z0 + height / 2.0)))
    top_edges = c.edges().filter_by(Axis.Z, reverse=True)
    # Pick edges at z = z0 + height
    top_circle = [e for e in top_edges if abs(e.center().Z - (z0 + height)) < 1e-4]
    if top_circle:
        c = chamfer(top_circle, length=ch)
    return c


def check_geometric_invariants(
    params: dict[str, float | None],
    solid: Solid,
    slot_cut_volume_mm3: float | None = None,
) -> list[str]:
    """Fail loudly on known physical/geometric interference traps."""
    errors: list[str] = []
    plate_w = float(params["plate_w"])
    slot_w = float(params["slot_w"])
    slot_l = float(params["slot_l"])
    slot_r = float(params["slot_r"])
    slot_off = float(params["slot_edge_offset"])
    screw_x = float(params["screw_x"])
    screw_d = float(params["screw_d"])
    min_wall = float(params["min_slot_screw_wall_mm"])
    plate_t = float(params["plate_t"])
    curve_r = params["curve_r"]

    slot_x = plate_w / 2.0 - slot_off
    slot_inner_x = slot_x - slot_w / 2.0
    screw_outer_x = screw_x + screw_d / 2.0
    wall_gap = slot_inner_x - screw_outer_x
    if wall_gap < min_wall:
        errors.append(
            f"SLOT_SCREW_COLLISION: gap between strap slot inner edge ({slot_inner_x:.2f} mm) "
            f"and screw hole outer edge ({screw_outer_x:.2f} mm) is {wall_gap:.2f} mm "
            f"(< {min_wall:.2f} mm min). Check plate_w={plate_w}."
        )

    bb = solid.bounding_box()
    if curve_r is not None:
        if bb.size.X < 0.96 * plate_w:
            errors.append(
                f"CURVED_CHORD_SHRINK: curved carrier X span {bb.size.X:.2f} mm is below "
                f"96% of nominal plate_w ({plate_w:.2f} mm) at curve_r={curve_r}."
            )
        nominal_slot_area = slot_w * slot_l - (4.0 - math.pi) * (slot_r**2)
        nominal_flat_cut = 2.0 * nominal_slot_area * plate_t
        if slot_cut_volume_mm3 is not None and slot_cut_volume_mm3 > 1.6 * nominal_flat_cut:
            errors.append(
                f"CURVED_SLOT_GOUGE: slot cut removed {slot_cut_volume_mm3:.1f} mm^3 "
                f"(> 1.6x flat nominal {nominal_flat_cut:.1f} mm^3) at curve_r={curve_r}."
            )

    return errors


def build_carrier(params: dict[str, float | None]) -> tuple[Solid, float]:
    plate_w = float(params["plate_w"])
    plate_l = float(params["plate_l"])
    plate_t = float(params["plate_t"])
    corner_r = float(params["corner_r"])
    slot_w = float(params["slot_w"])
    slot_l = float(params["slot_l"])
    slot_r = float(params["slot_r"])
    slot_off = float(params["slot_edge_offset"])
    peg_r = float(params["peg_d"]) / 2.0
    peg_h = float(params["peg_h"])
    peg_ch = float(params["peg_chamfer"])
    peg_xy = float(params["peg_xy"])
    screw_r = float(params["screw_d"]) / 2.0
    screw_x = float(params["screw_x"])
    curve_r = params["curve_r"]

    if curve_r is None:
        base_sk = RectangleRounded(plate_w, plate_l, corner_r)
        plate = extrude(base_sk, amount=plate_t)
    else:
        r = float(curve_r)
        outer = Cylinder(r + plate_t, plate_l).rotate(Axis.X, 90.0).move(Location((0, 0, -r)))
        inner = Cylinder(r, plate_l + 2.0).rotate(Axis.X, 90.0).move(Location((0, 0, -r)))
        ring = outer - inner
        clip = Box(plate_w, plate_l, r + plate_t).move(Location((0, 0, -r + (r + plate_t) / 2.0)))
        band = ring & clip
        landing = Box(46.0, plate_l, plate_t).move(Location((0, 0, plate_t / 2.0)))
        plate = band + landing
        # Light vertical corner fillet on flat landing ends skipped to match make_prototype.py

    # Dock pegs on top (+Z = plate_t)
    for px in (-peg_xy, peg_xy):
        for py in (-peg_xy, peg_xy):
            plate = plate + _peg_solid(px, py, plate_t, peg_r, peg_h, peg_ch)

    # Two through screw holes
    for sx in (-screw_x, screw_x):
        hole = Cylinder(screw_r, 80.0).move(Location((sx, 0.0, 0.0)))
        plate = plate - hole

    vol_before_slots = float(plate.volume)

    # Two strap slots
    slot_x = plate_w / 2.0 - slot_off
    slot_z0 = -50.0 if curve_r is not None else -1.0
    slot_h = 60.0 if curve_r is not None else (plate_t + 2.0)
    for sx in (-slot_x, slot_x):
        plate = plate - _slot_prism(slot_w, slot_l, slot_r, slot_h, slot_z0, sx)

    slot_cut_vol = vol_before_slots - float(plate.volume)
    _ = fillet  # imported explicitly for future DI-03 extensions
    return plate, slot_cut_vol


def main() -> int:
    parser = argparse.ArgumentParser(description="Build SPARK v02 forearm carrier")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--override", action="append", default=[])
    args = parser.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    params = parse_overrides(args.override)

    solid, slot_cut_vol = build_carrier(params)
    errors = check_geometric_invariants(params, solid, slot_cut_vol)

    bb = solid.bounding_box()
    solids_count = len(solid.solids())
    faces_count = len(solid.faces())
    measurements = {
        "part": "forearm_carrier_v02",
        "solids": solids_count,
        "faces": faces_count,
        "valid": bool(solid.is_valid),
        "bbox_mm": [round(float(bb.size.X), 4), round(float(bb.size.Y), 4), round(float(bb.size.Z), 4)],
        "volume_mm3": round(float(solid.volume), 3),
        "slot_cut_volume_mm3": round(slot_cut_vol, 3),
        "parameters": params,
        "invariant_errors": errors,
    }
    (out / "measurements.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")

    if errors:
        print(json.dumps({"status": "failed", "invariant_errors": errors}, indent=2))
        return 1

    name = (
        f"forearm_carrier_curved_R{float(params['curve_r']):g}"
        if params["curve_r"] is not None
        else "forearm_carrier"
    )
    export_step(solid, str(out / f"{name}.step"))
    export_stl(solid, str(out / f"{name}.stl"), tolerance=0.05, angular_tolerance=0.2)
    print(json.dumps({"status": "ok", "measurements": measurements}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
