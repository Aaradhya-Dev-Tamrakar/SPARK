# SPARK wrist pocket CAD and slicing comparison

This trial uses one 36 × 27 × 6 mm v01 pocket coupon. The STEP is the solid model and the STL is its tessellated export. The first two runs used the same PrusaSlicer 2.9.7 executable, same TPU estimate profile and same orientation, with the floor on the bed.

| Route | CAD or mesh evidence | Layers | Time | Filament |
| --- | --- | ---: | ---: | ---: |
| CadQuery STL → PrusaSlicer | Original mesh, 908 triangles | 30 | 27 min 50 s | 1,325.69 mm / 3.83 g |
| Blender 5.2.3 STL round trip → PrusaSlicer | Same 908 oriented triangles, closed manifold with consistent winding, 36 × 27 × 6 mm | 30 | 27 min 50 s | 1,325.69 mm / 3.83 g |
| Autodesk Fusion 2705.1.15 native FFF, Bambu Lab A1 | Same STEP, verified as one 36 × 27 × 6 mm solid | 30 | 25 min 14 s | 1.2 m (rounded) / 2,848 mm³ / 3.42 g (calculated) |
| FreeCAD native CAD export → external slicer | The FreeCAD MCP GUI connection was unavailable and its headless executable was missing during v01. CadQuery produced the baseline. | — | — | — |

The two PrusaSlicer outputs contain the same sequence of 17,756 non-comment G-code commands. The comparison shows that this Blender round trip preserved the geometry and had no effect on the generated machine commands. It does not benchmark Blender remeshing, smoothing or support design. Results are estimates for a coupon with a generic printer profile.

## Native Fusion run on the Bambu Lab A1

Fusion generated the native additive toolpath using its Bambu Lab A1 machine definition. The model was arranged flat with zero platform clearance. Fusion Print Statistics reported 25:14, 30 layers, 1.2 m (rounded), 2,848 mm³ and 0% support time. The comparable mass is 3.42 g using the PrusaSlicer estimate density of 1.20 g/cm³. Fusion estimated 2 min 36 s less time and about 0.41 g less material for this configuration.

The Fusion document preset was based on PLA (Direct Drive) because no named TPU preset appeared in the loaded Fusion library. It used 0.20 mm first and subsequent layers, 0.4 mm extrusion width, three perimeters, four top and bottom shells, 25% gyroid, 20 mm/s external perimeters, 25 mm/s for internal perimeters and infill, 225°C nozzle, 55°C bed, zero retraction, one skirt loop and no generated supports. Other Fusion defaults remained, including 120 mm/s travel, a first-layer speed multiplier, and separate bridge and cooling behavior. The PrusaSlicer baseline used a generic machine and its own extrusion widths, speed rules and motion estimates. The delta therefore describes these two setups and cannot isolate slicer engine performance.

This was a preview. For the first physical print, use Bambu Studio's A1 profile for the installed nozzle and select a filament preset that matches the actual TPU spool and build plate. Autodesk documents an A1 post, and Bambu lists a 0.4 mm stock nozzle, 1.75 mm filament and TPU support. [Autodesk A1 support](https://www.autodesk.com/products/fusion-360/blog/fusion-bambu-lab-printer-support/) · [Bambu Lab A1 quick start and specifications](https://cdn1.bambulab.com/documentation/quick-start-a75adcb1d5d5e/Quick%20Start%20Guide%20for%20A1.pdf)

## Choose the tool by the work

- **FreeCAD** is a good fit for keeping a local editable master for pockets, bosses, clearances and part dimensions. Use STEP for solid exchange and a dedicated FFF slicer for the print job. [FreeCAD features](https://www.freecad.org/features.php)
- **Blender** is a good fit for inspecting and editing polygon meshes and developing the enclosure's appearance. Its STL options expose scale and axis conversions. Keep the mesh's dimensions and topology in view when using it as an intermediate step before the slicer. [STL options](https://docs.blender.org/manual/en/5.2/files/import_export/stl.html) · [3D Print Toolbox](https://docs.blender.org/manual/en/4.1/addons/mesh/3d_print_toolbox.html)
- **Autodesk Fusion** is a good fit when the same environment should handle dimensioned CAD, additive setup, simulation and print statistics. Autodesk documents FFF in Personal Use. Use a compatible machine definition and post for the destination printer. [FFF tutorial](https://help.autodesk.com/cloudhelp/ENU/Fusion-CAM/files/MFG-TUT-ADDITIVE-FFF.htm) · [Print statistics](https://help.autodesk.com/cloudhelp/ENU/Fusion-CAM/files/MFG-AM-PRINT-STATISTICS.htm) · [Personal Use](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/Fusion-360-Free-License-Changes.html)
- **PrusaSlicer** is the repeatable reference for this local workflow. Keep its engine and profile fixed when the question is how a CAD or mesh app changed the exported geometry. [PrusaSlicer project](https://github.com/prusa3d/PrusaSlicer)

