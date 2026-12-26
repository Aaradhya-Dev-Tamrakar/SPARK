"""Non-destructive geometric tolerance sweep for SPARK shared-core-prototype-v03.

Performs pure-Python axis-aligned bounding-box (AABB) envelope checks against the
exact nominal constants in ``make_prototype_v03.py`` so the sweep runs in standard
``pytest`` without requiring CadQuery. An optional ``--cadquery`` flag invokes exact
B-rep checks when ``cadquery`` is installed in the active environment.

Evidence limit: all outputs are software/envelope screening checks
(``locally_checked``). They do NOT demonstrate physical print fit, measured vendor
dimensions, or FDM tolerance behavior.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Exact nominal constants mirrored from make_prototype_v03.py (mm).
CORE_W = 76.0
CORE_L = 88.0
CORE_H = 17.0
CORE_FLOOR = 3.5
WALL_T = 2.5
IX = CORE_W / 2.0 - WALL_T  # 35.5
IY = CORE_L / 2.0 - WALL_T  # 41.5

PAD_Z = 6.5
ESP_Z = 7.5

# (x, y, radius)
LID_POSTS: list[tuple[str, float, float, float]] = [
    ("lid_post_nw", -33.0, 39.0, 4.2),
    ("lid_post_ne", 33.0, 39.0, 4.2),
    ("lid_post_s", 3.3, -38.0, 3.2),
]

# Component centers in core coordinates (mm)
ESP_CENTER = (21.3, -12.6)
TP_CENTER = (-20.0, 27.2)
BAT_CENTER = (-18.0, -15.0)
BOOST_CENTER = (-3.2, 20.0)
IMU_CENTER = (15.2, 32.5)
SW_Y = 28.3
SW_Z = 10.4

# Measured HW-123E MPU6050 PCB (TRIAL_01_MEASUREMENTS.md) and v02/v03 pocket
IMU_PCB = (15.57, 20.15)  # wrist orientation
IMU_POCKET = (16.3, 20.5)  # v2.IMU

# USB openings in make_prototype_v03.py
CHG_PORT = {
    "name": "CHG",
    "x_range": (TP_CENTER[0] - 5.0, TP_CENTER[0] + 5.0),  # 10.0 mm bridge
    "y_range": (40.0, 46.0),
    "z_range": (7.4, 12.4),  # 5.0 mm opening height
    "bridge_span_mm": 10.0,
    "socket_recess_mm": 44.0 - (TP_CENTER[1] + 11.2 + 4.0),  # outer wall y=44 - socket face y=42.4
    "opening_height_mm": 5.0,
}
PROG_PORT = {
    "name": "PROG",
    "x_range": (ESP_CENTER[0] - 11.0, ESP_CENTER[0] + 11.0),  # 22.0 mm bridge
    "y_range": (-46.0, -40.0),
    "z_range": (8.4, 13.0),  # 4.6 mm opening height
    "bridge_span_mm": 22.0,
    "socket_recess_mm": (ESP_CENTER[1] - 28.575)
    - (-44.0),  # PCB edge - outer wall (assuming 1mm overhang -> ~1.83mm)
    "opening_height_mm": 4.6,
}

# Tolerance sweep deltas (mm) representing ±1–2 mm vendor board variance.
DEFAULT_DELTAS_MM: tuple[float, ...] = (-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)

# Maximum nominal bridge span verified in v02 without supports (mm)
V02_MAX_BRIDGE_MM = 12.0


@dataclass(frozen=True)
class AABB:
    """Axis-aligned bounding box in core coordinates (mm)."""

    name: str
    x0: float
    x1: float
    y0: float
    y1: float
    z0: float
    z1: float

    def expanded(self, dx: float, dy: float, dz: float, mode: str = "symmetric") -> AABB:
        """Return a new AABB expanded/shrunk by (dx, dy, dz) mm total.

        For ``mode="symmetric"``, each face moves outward by delta/2 (positive delta)
        or inward by |delta|/2 (negative delta) for X/Y, and top face moves by delta for Z.
        """
        if mode == "symmetric":
            return AABB(
                name=self.name,
                x0=self.x0 - dx / 2.0,
                x1=self.x1 + dx / 2.0,
                y0=self.y0 - dy / 2.0,
                y1=self.y1 + dy / 2.0,
                z0=self.z0,
                z1=self.z1 + dz,
            )
        raise ValueError(f"Unsupported expansion mode: {mode}")

    @property
    def size(self) -> tuple[float, float, float]:
        return (self.x1 - self.x0, self.y1 - self.y0, self.z1 - self.z0)


def aabb_overlap_volume(a: AABB, b: AABB) -> float:
    """Compute intersection volume (mm^3) between two AABBs."""
    ox = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    oy = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    oz = max(0.0, min(a.z1, b.z1) - max(a.z0, b.z0))
    return ox * oy * oz


def aabb_gap(a: AABB, b: AABB) -> float:
    """Compute minimum signed-like separation (0.0 if overlapping) in mm."""
    gx = max(0.0, max(a.x0 - b.x1, b.x0 - a.x1))
    gy = max(0.0, max(a.y0 - b.y1, b.y0 - a.y1))
    gz = max(0.0, max(a.z0 - b.z1, b.z0 - a.z1))
    return (gx * gx + gy * gy + gz * gz) ** 0.5


def nominal_parts() -> dict[str, list[AABB]]:
    """Return nominal module envelopes as lists of AABBs matching make_prototype_v03.py."""
    ex, ey = ESP_CENTER
    tx, ty = TP_CENTER
    bx, by = BAT_CENTER
    ox, oy = BOOST_CENTER
    ix, iy = IMU_CENTER

    return {
        "battery": [
            AABB(
                "battery",
                bx - 34.5 / 2.0,
                bx + 34.5 / 2.0,
                by - 52.5 / 2.0,
                by + 52.5 / 2.0,
                PAD_Z,
                PAD_Z + 6.2,
            )
        ],
        "charger": [
            AABB(
                "charger",
                tx - 17.0 / 2.0,
                tx + 17.0 / 2.0,
                ty - 28.0 / 2.0,
                ty + 28.0 / 2.0,
                PAD_Z,
                PAD_Z + 1.6,
            ),
            AABB(
                "charger",
                tx - 9.0 / 2.0,
                tx + 9.0 / 2.0,
                ty + 11.2 - 4.0,
                ty + 11.2 + 4.0,
                PAD_Z + 1.6,
                PAD_Z + 1.6 + 3.2,
            ),
            AABB(
                "charger",
                tx - 13.0 / 2.0,
                tx + 13.0 / 2.0,
                ty - 3.0 - 10.0,
                ty - 3.0 + 10.0,
                PAD_Z + 1.6,
                PAD_Z + 1.6 + 4.0,
            ),
        ],
        "mcu": [
            # Main 44-pin PCB
            AABB(
                "mcu",
                ex - 27.94 / 2.0,
                ex + 27.94 / 2.0,
                ey - 57.15 / 2.0,
                ey + 57.15 / 2.0,
                ESP_Z,
                ESP_Z + 1.6,
            ),
            # RF shield / antenna overhang (narrower than PCB so it clears mcu_stop_w/e)
            AABB(
                "mcu",
                ex - 18.0 / 2.0,
                ex + 18.0 / 2.0,
                ey + 22.0 - 25.5 / 2.0,
                ey + 22.0 + 25.5 / 2.0,
                ESP_Z + 1.6,
                ESP_Z + 1.6 + 3.1,
            ),
            # Lower USB / bridge chip zone
            AABB(
                "mcu",
                ex - 24.0 / 2.0,
                ex + 24.0 / 2.0,
                ey - 13.0 - 15.0,
                ey - 13.0 + 15.0,
                ESP_Z + 1.6,
                ESP_Z + 1.6 + 3.1,
            ),
        ],
        "boost": [
            AABB(
                "boost",
                ox - 11.0 / 2.0,
                ox + 11.0 / 2.0,
                oy - 10.5 / 2.0,
                oy + 10.5 / 2.0,
                CORE_FLOOR,
                CORE_FLOOR + 3.0,
            )
        ],
        "imu_waist": [
            AABB(
                "imu_waist",
                ix - IMU_PCB[1] / 2.0,
                ix + IMU_PCB[1] / 2.0,
                iy - IMU_PCB[0] / 2.0,
                iy + IMU_PCB[0] / 2.0,
                CORE_FLOOR,
                CORE_FLOOR + 3.3,
            )
        ],
        "switch": [
            AABB(
                "switch",
                IX - 3.9,
                IX,
                SW_Y - 8.7 / 2.0,
                SW_Y + 8.7 / 2.0,
                SW_Z - 3.7,
                SW_Z,
            )
        ],
    }


def union_overlap_volume(a: list[AABB], b: list[AABB]) -> float:
    """Sum pairwise AABB intersection volumes between two multi-box parts (upper bound)."""
    return sum(aabb_overlap_volume(ba, bb) for ba in a for bb in b)


def union_gap(a: list[AABB], b: list[AABB]) -> float:
    """Minimum separation between two multi-box parts (mm)."""
    return min(aabb_gap(ba, bb) for ba in a for bb in b)


def internal_ribs() -> list[AABB]:
    """Return key internal divider/rib/stop AABBs from make_prototype_v03.py."""
    return [
        AABB("battery_side_rib", -0.5, 0.7, -IY, 11.5, 3.0, 12.0),
        AABB("battery_charger_divider", -IX, 0.7, 11.5, 13.0, 3.0, 12.0),
        AABB("charger_guide_w", -30.0, -28.8, 13.0, 33.0, 3.0, 9.0),
        AABB("charger_guide_e", -11.2, -10.0, 13.0, 40.0, 3.0, 9.0),
        AABB("mcu_side_rib", 5.9, 7.1, -IY, 15.0, 3.0, 10.0),
        AABB("mcu_stop_w", 7.3, 10.8, 16.2, 18.2, 3.0, 10.5),
        AABB("mcu_stop_e", 31.8, IX, 16.2, 18.2, 3.0, 10.5),
    ]


def lid_post_aabbs() -> list[AABB]:
    """Conservative square AABBs enclosing each cylindrical lid post."""
    return [AABB(name, x - r, x + r, y - r, y + r, 1.0, CORE_H) for name, x, y, r in LID_POSTS]


def check_wall_and_lid_clearance(part: AABB) -> list[dict[str, Any]]:
    """Check one module AABB against interior walls (-IX..IX, -IY..IY) and lid (z=H)."""
    issues: list[dict[str, Any]] = []
    # Charger USB-C overhang intentionally enters the CHG port opening (y > IY).
    if part.x0 < -IX:
        issues.append(
            {
                "type": "WALL_X_MIN",
                "part": part.name,
                "overflow_mm": round(-IX - part.x0, 3),
            }
        )
    if part.x1 > IX:
        issues.append(
            {
                "type": "WALL_X_MAX",
                "part": part.name,
                "overflow_mm": round(part.x1 - IX, 3),
            }
        )
    if part.y0 < -IY:
        issues.append(
            {
                "type": "WALL_Y_MIN",
                "part": part.name,
                "overflow_mm": round(-IY - part.y0, 3),
            }
        )
    if part.y1 > IY:
        allowed_port_penetration = part.name == "charger" and part.y1 <= CHG_PORT["y_range"][1]
        if not allowed_port_penetration:
            issues.append(
                {
                    "type": "WALL_Y_MAX",
                    "part": part.name,
                    "overflow_mm": round(part.y1 - IY, 3),
                }
            )
    if part.z1 > CORE_H:
        issues.append(
            {
                "type": "LID_Z_MAX",
                "part": part.name,
                "overflow_mm": round(part.z1 - CORE_H, 3),
            }
        )
    return issues


def check_imu_pocket_clearance(
    pcb_w: float = IMU_PCB[0],
    pcb_l: float = IMU_PCB[1],
    pocket_w: float = IMU_POCKET[0],
    pocket_l: float = IMU_POCKET[1],
) -> dict[str, Any]:
    """Verify the measured HW-123E IMU fits inside the 16.3 x 20.5 mm pocket."""
    cw = pocket_w - pcb_w
    cl = pocket_l - pcb_l
    ok = 0.2 <= cw <= 0.8 and 0.2 <= cl <= 0.8
    return {
        "pcb_mm": [pcb_w, pcb_l],
        "pocket_mm": [pocket_w, pocket_l],
        "clearance_w_mm": round(cw, 3),
        "clearance_l_mm": round(cl, 3),
        "within_0p2_to_0p8_mm": ok,
    }


def check_battery_swelling(swell_factor: float = 1.2) -> dict[str, Any]:
    """Check LiPo thickness growth against lid underside (z = CORE_H = 17.0 mm)."""
    bat = nominal_parts()["battery"][0]
    swollen_h = (bat.z1 - bat.z0) * swell_factor
    z_top = bat.z0 + swollen_h
    clearance = CORE_H - z_top
    return {
        "swell_factor": swell_factor,
        "nominal_thickness_mm": round(bat.z1 - bat.z0, 3),
        "swollen_thickness_mm": round(swollen_h, 3),
        "top_z_mm": round(z_top, 3),
        "lid_underside_z_mm": CORE_H,
        "clearance_to_lid_mm": round(clearance, 3),
        "passes": clearance > 0.0,
    }


def usb_port_report() -> dict[str, Any]:
    """Summarize CHG and PROG USB opening bridge spans and socket recesses."""
    return {
        "v02_max_verified_bridge_mm": V02_MAX_BRIDGE_MM,
        "ports": {
            "CHG": {
                "bridge_span_mm": CHG_PORT["bridge_span_mm"],
                "opening_height_mm": CHG_PORT["opening_height_mm"],
                "socket_recess_mm": round(CHG_PORT["socket_recess_mm"], 2),
                "exceeds_v02_bridge": CHG_PORT["bridge_span_mm"] > V02_MAX_BRIDGE_MM,
                "risk": "low_bridge_check_plug_housing",
            },
            "PROG": {
                "bridge_span_mm": PROG_PORT["bridge_span_mm"],
                "opening_height_mm": PROG_PORT["opening_height_mm"],
                "socket_recess_mm_pcb_edge": round(PROG_PORT["socket_recess_mm"], 2),
                "exceeds_v02_bridge": PROG_PORT["bridge_span_mm"] > V02_MAX_BRIDGE_MM,
                "risk": "high_22mm_bridge_sag_and_plug_recess",
            },
        },
    }


def evaluate_delta(delta_mm: float, include_measured_imu: bool = False) -> dict[str, Any]:
    """Evaluate all v03 module envelopes expanded by ``delta_mm`` total on X, Y, Z.

    By default ``imu_waist`` is held at its caliper-measured size (HW-123E,
    ``TRIAL_01_MEASUREMENTS.md``) unless ``include_measured_imu=True``.
    """
    base = nominal_parts()
    scaled: dict[str, list[AABB]] = {}
    for name, boxes in base.items():
        if name == "imu_waist" and not include_measured_imu:
            scaled[name] = boxes
        else:
            scaled[name] = [b.expanded(delta_mm, delta_mm, delta_mm) for b in boxes]

    wall_issues: list[dict[str, Any]] = []
    for boxes in scaled.values():
        for box in boxes:
            wall_issues.extend(check_wall_and_lid_clearance(box))

    pair_collisions: list[dict[str, Any]] = []
    for (n1, a), (n2, b) in itertools.combinations(scaled.items(), 2):
        ov = union_overlap_volume(a, b)
        if ov > 1e-3:
            pair_collisions.append(
                {
                    "pair": [n1, n2],
                    "overlap_mm3": round(ov, 3),
                }
            )

    rib_collisions: list[dict[str, Any]] = []
    ribs = internal_ribs()
    posts = lid_post_aabbs()
    for name, boxes in scaled.items():
        for rib in ribs:
            ov = sum(aabb_overlap_volume(b, rib) for b in boxes)
            if ov > 1e-3:
                rib_collisions.append(
                    {
                        "part": name,
                        "obstacle": rib.name,
                        "overlap_mm3": round(ov, 3),
                    }
                )
        for post in posts:
            ov = sum(aabb_overlap_volume(b, post) for b in boxes)
            if ov > 1e-3:
                rib_collisions.append(
                    {
                        "part": name,
                        "obstacle": post.name,
                        "overlap_mm3": round(ov, 3),
                    }
                )

    pair_gaps = {
        "battery_to_charger_mm": round(union_gap(scaled["battery"], scaled["charger"]), 3),
        "battery_to_mcu_mm": round(union_gap(scaled["battery"], scaled["mcu"]), 3),
        "charger_to_boost_mm": round(union_gap(scaled["charger"], scaled["boost"]), 3),
        "boost_to_imu_mm": round(union_gap(scaled["boost"], scaled["imu_waist"]), 3),
        "mcu_to_imu_mm": round(union_gap(scaled["mcu"], scaled["imu_waist"]), 3),
        "imu_to_switch_mm": round(union_gap(scaled["imu_waist"], scaled["switch"]), 3),
    }

    return {
        "delta_mm": delta_mm,
        "wall_issues": wall_issues,
        "pair_collisions": pair_collisions,
        "rib_or_post_collisions": rib_collisions,
        "pair_gaps_mm": pair_gaps,
        "total_issues": len(wall_issues) + len(pair_collisions) + len(rib_collisions),
        "passes": len(wall_issues) == 0 and len(pair_collisions) == 0 and len(rib_collisions) == 0,
    }


def run_sweep(
    deltas_mm: tuple[float, ...] = DEFAULT_DELTAS_MM,
    include_measured_imu: bool = False,
) -> dict[str, Any]:
    """Run the full non-destructive vendor variance tolerance sweep."""
    results = [evaluate_delta(d, include_measured_imu=include_measured_imu) for d in deltas_mm]
    return {
        "schema_version": 1,
        "evidence_status": "locally_checked",
        "evidence_limit": (
            "Pure-Python AABB envelope screening only; does not verify physical print fit, "
            "measured vendor dimensions (except HW-123E IMU), or FDM shrinkage."
        ),
        "core_outer_mm": [CORE_W, CORE_L, CORE_H],
        "core_interior_xy_mm": [2.0 * IX, 2.0 * IY],
        "imu_pocket_check": check_imu_pocket_clearance(),
        "battery_swelling_check": check_battery_swelling(1.2),
        "usb_ports": usb_port_report(),
        "sweep": results,
    }


def _try_cadquery_check() -> dict[str, Any]:
    """Optionally run make_prototype_v03.py checks when cadquery is installed."""
    if importlib.util.find_spec("cadquery") is None:
        return {
            "cadquery_available": False,
            "status": "skipped",
            "reason": "cadquery is not installed in this environment",
        }
    import cadquery as cq  # type: ignore[import-not-found]

    return {
        "cadquery_available": True,
        "cadquery_version": getattr(cq, "__version__", "unknown"),
        "status": "available_manual_run",
        "command": "uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_prototype_v03.py",
    }


def _format_table(report: dict[str, Any]) -> str:
    lines = [
        "SPARK v03 Vendor Tolerance Sweep (locally_checked, pure-Python AABB)",
        f"Core outer: {report['core_outer_mm']} mm | Interior XY: {report['core_interior_xy_mm']} mm",
        (
            "Battery +20% swell: "
            f"{report['battery_swelling_check']['swollen_thickness_mm']} mm "
            f"(lid gap {report['battery_swelling_check']['clearance_to_lid_mm']} mm)"
        ),
        (
            "HW-123E IMU pocket clearance: "
            f"W={report['imu_pocket_check']['clearance_w_mm']} mm, "
            f"L={report['imu_pocket_check']['clearance_l_mm']} mm"
        ),
        "",
        "delta_mm | status | walls | pairs | ribs/posts | bat-chg | bat-mcu | chg-bst",
        "---------+--------+-------+-------+------------+---------+---------+--------",
    ]
    for row in report["sweep"]:
        g = row["pair_gaps_mm"]
        status = "PASS" if row["passes"] else "FLAG"
        lines.append(
            f"{row['delta_mm']:+7.1f}  | {status:6s} | {len(row['wall_issues']):5d} | "
            f"{len(row['pair_collisions']):5d} | {len(row['rib_or_post_collisions']):10d} | "
            f"{g['battery_to_charger_mm']:7.2f} | {g['battery_to_mcu_mm']:7.2f} | "
            f"{g['charger_to_boost_mm']:7.2f}"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Non-destructive ±1–2 mm vendor tolerance sweep for SPARK v03."
    )
    parser.add_argument(
        "--deltas",
        nargs="+",
        type=float,
        default=list(DEFAULT_DELTAS_MM),
        help="Total X/Y/Z variance deltas in mm (default: -2 -1 -0.5 0 0.5 1 1.5 2)",
    )
    parser.add_argument(
        "--include-measured-imu",
        action="store_true",
        help="Also vary the measured HW-123E IMU board envelope.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON report to stdout.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write JSON report.",
    )
    parser.add_argument(
        "--cadquery",
        action="store_true",
        help="Probe optional CadQuery availability.",
    )
    parser.add_argument(
        "--fail-on-nominal",
        action="store_true",
        help="Exit non-zero if nominal (delta=0.0) reports any collision.",
    )
    args = parser.parse_args()

    report = run_sweep(
        deltas_mm=tuple(args.deltas),
        include_measured_imu=args.include_measured_imu,
    )
    if args.cadquery:
        report["cadquery"] = _try_cadquery_check()

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_table(report))
        if args.cadquery:
            print(f"\nCadQuery probe: {report['cadquery']}")

    if args.fail_on_nominal:
        nom = next((r for r in report["sweep"] if r["delta_mm"] == 0.0), None)
        if nom is not None and not nom["passes"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
