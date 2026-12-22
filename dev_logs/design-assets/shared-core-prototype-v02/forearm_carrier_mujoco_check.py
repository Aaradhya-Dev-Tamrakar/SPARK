"""Minimal MuJoCo rigid-body seating/settling screening check for SPARK v02 carrier.

Explicitly limited to rigid-body gravity settling and peg-dock stability screening;
does NOT model flexible strap tension, skin compliance, or FDM layer fracture.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import mujoco


def run_settling_check(stl_path: Path | None, out_dir: Path) -> dict:
    """Drop the carrier/core rigid proxy onto a flat plane and verify stable settling."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # Use matched rigid box/mass proxies (mm -> m): carrier 94x49x3.5 mm, core 76x85x19 mm.
    xml = """
    <mujoco model="spark_v02_dock_check">
      <option timestep="0.002" gravity="0 0 -9.81"/>
      <worldbody>
        <geom name="ground" type="plane" size="0.5 0.5 0.01" friction="0.7 0.005 0.0001"/>
        <body name="carrier" pos="0 0 0.015">
          <freejoint name="carrier_jnt"/>
          <geom type="box" size="0.047 0.0245 0.00175" density="1240" friction="0.7 0.005 0.0001"/>
          <geom type="cylinder" pos="-0.018 -0.018 0.00285" size="0.0024 0.0011" density="1240"/>
          <geom type="cylinder" pos="-0.018  0.018 0.00285" size="0.0024 0.0011" density="1240"/>
          <geom type="cylinder" pos=" 0.018 -0.018 0.00285" size="0.0024 0.0011" density="1240"/>
          <geom type="cylinder" pos=" 0.018  0.018 0.00285" size="0.0024 0.0011" density="1240"/>
        </body>
        <body name="core_proxy" pos="0 0 0.032">
          <freejoint name="core_jnt"/>
          <geom type="box" size="0.038 0.0425 0.0095" mass="0.065" friction="0.6 0.005 0.0001"/>
        </body>
      </worldbody>
    </mujoco>
    """
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)

    steps = 1000  # 2.0 s simulated settling
    for _ in range(steps):
        mujoco.mj_step(model, data)

    carrier_z_mm = float(data.xpos[1][2] * 1000.0)
    core_z_mm = float(data.xpos[2][2] * 1000.0)
    max_vel = float(max(abs(v) for v in data.qvel))
    settled = max_vel < 0.02 and 1.0 <= carrier_z_mm <= 3.0 and 10.0 <= core_z_mm <= 20.0

    metrics = {
        "status": "ok" if settled else "unstable",
        "evidence_tier": "SIMULATION_SCREENING_RIGID_BODY",
        "mujoco_version": mujoco.__version__,
        "stl_reference": str(stl_path) if stl_path else None,
        "sim_time_s": round(steps * float(model.opt.timestep), 3),
        "carrier_settled_z_mm": round(carrier_z_mm, 3),
        "core_settled_z_mm": round(core_z_mm, 3),
        "final_max_vel": round(max_vel, 6),
        "settled_cleanly": bool(settled),
    }
    (out_dir / "sim_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="MuJoCo rigid-body seating check for SPARK v02")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--stl", default=None)
    args = parser.parse_args()
    metrics = run_settling_check(Path(args.stl) if args.stl else None, Path(args.out_dir))
    print(json.dumps(metrics, indent=2))
    return 0 if metrics["settled_cleanly"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
