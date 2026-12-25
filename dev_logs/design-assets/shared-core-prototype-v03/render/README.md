# Render scripts

One-off scripts behind the v02 exploded views and the v03 layout image. Each image takes a Blender render, then a label step. They need Blender 5.3 and the Segoe UI font on Windows.

| Image | Render script | STL folder | Label script |
|---|---|---|---|
| `../../shared-core-prototype-v02/preview_exploded.png` | `overview.py` | v02 | `overview_label.py` |
| `../../shared-core-prototype-v02/preview_exploded_core.png` | `core_row.py` | v02 | `core_row_label.py` |
| `../../shared-core-prototype-v02/preview_exploded_wrist.png` | `wrist_row.py` | v02 | `wrist_and_layout_label.py` |
| `../internal_layout.png` | `internal_layout.py` | v03 | `wrist_and_layout_label.py` |

Render into an existing work folder outside the repo:

`blender --background --factory-startup --python-exit-code 1 --python <script> -- <STL folder> <work folder>`

- `overview_label.py` and `core_row_label.py` take `<work folder> <output png>`.
- `wrist_and_layout_label.py` takes no arguments. Run it from a folder holding `wr/` (the wrist render) and `in/` (the layout render). It writes `out.png` into each.
- Run the label scripts with `uv run --no-project --with pillow python <script>`.

The electronics are simplified blocks. `internal_layout.py` still draws the MPU6050 at the 16 × 21 mm listing size.
