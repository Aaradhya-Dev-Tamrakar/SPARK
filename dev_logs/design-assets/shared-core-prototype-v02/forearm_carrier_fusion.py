"""Build the v02 flat forearm carrier as an editable Autodesk Fusion design.

Runs inside Fusion (Fusion MCP `fusion_mcp_execute`, featureType "script"), not
in plain Python. Opens a new unsaved design; save it by hand afterwards.
Expected: 94 x 49 x 5.7 mm, 15359.357 mm^3, 40 faces, one solid, same as
forearm_carrier.step. API lengths are in cm; expressions carry their own units.
"""

import adsk.core
import adsk.fusion

P = adsk.core.Point3D.create
VI = adsk.core.ValueInput.createByString

PARAMS = [
    ("plate_w", "94 mm", "Plate width, X"),
    ("plate_l", "49 mm", "Plate length, Y"),
    ("plate_t", "3.5 mm", "Plate thickness"),
    ("corner_r", "5 mm", "Plate corner radius"),
    ("slot_w", "3.5 mm", "Strap slot width"),
    ("slot_l", "33 mm", "Strap slot length"),
    ("slot_r", "1.5 mm", "Strap slot corner radius"),
    ("slot_inset", "6 mm", "Slot centre to plate edge"),
    ("peg_d", "4.8 mm", "Dock peg diameter"),
    ("peg_h", "2.2 mm", "Dock peg height"),
    ("peg_c", "0.4 mm", "Dock peg tip chamfer"),
    ("dock_pitch", "36 mm", "Dock peg spacing"),
    ("screw_d", "2.9 mm", "Screw clearance hole"),
    ("screw_pitch", "42 mm", "Screw hole spacing"),
]


def run(_context: str):
    app = adsk.core.Application.get()
    app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    d = adsk.fusion.Design.cast(app.activeProduct)
    d.designType = adsk.fusion.DesignTypes.ParametricDesignType
    d.fusionUnitsManager.distanceDisplayUnits = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
    root = d.rootComponent
    for name, value, comment in PARAMS:
        d.userParameters.add(name, VI(value), "mm", comment)
    H = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
    V = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation
    F = adsk.fusion.FeatureOperations
    ext = root.features.extrudeFeatures

    def sketch(name):
        s = root.sketches.add(root.xYConstructionPlane)
        s.name = name
        return s

    def dim(s, a, b, orient, expr):
        g, h = a.geometry, b.geometry
        text = P((g.x + h.x) / 2 + 0.3, (g.y + h.y) / 2 + 0.3, 0)
        s.sketchDimensions.addDistanceDimension(a, b, orient, text).parameter.expression = expr

    def rect(s, x0, y0, x1, y1, w, ln, ox, oy):
        """Fully constrained rectangle; corner (x0, y0) is located from the origin."""
        lines = s.sketchCurves.sketchLines.addTwoPointRectangle(P(x0, y0, 0), P(x1, y1, 0))
        have = list(s.geometricConstraints)
        pts = []
        for i in range(4):
            line = lines.item(i)
            a, b = line.startSketchPoint, line.endSketchPoint
            pts += [a, b]
            done = any(
                (adsk.fusion.HorizontalConstraint.cast(c) or adsk.fusion.VerticalConstraint.cast(c))
                and c.line == line
                for c in have
            )
            if not done:
                if abs(a.geometry.y - b.geometry.y) < 1e-6:
                    s.geometricConstraints.addHorizontal(line)
                else:
                    s.geometricConstraints.addVertical(line)

        def at(x, y):
            return next(
                q for q in pts if abs(q.geometry.x - x) < 1e-6 and abs(q.geometry.y - y) < 1e-6
            )

        c0, cx, cy = at(x0, y0), at(x1, y0), at(x0, y1)
        dim(s, c0, cx, H, w)
        dim(s, c0, cy, V, ln)
        dim(s, s.originPoint, c0, H, ox)
        dim(s, s.originPoint, c0, V, oy)

    def circle(s, x, y, r, dia, ox, oy=None):
        c = s.sketchCurves.sketchCircles.addByCenterRadius(P(x, y, 0), r)
        text = P(x + r, y + r, 0)
        s.sketchDimensions.addDiameterDimension(c, text).parameter.expression = dia
        dim(s, s.originPoint, c.centerSketchPoint, H, ox)
        if oy:
            dim(s, s.originPoint, c.centerSketchPoint, V, oy)
        else:
            s.geometricConstraints.addHorizontalPoints(s.originPoint, c.centerSketchPoint)

    def extrude(profile, dist, op, name, start=None):
        i = ext.createInput(profile, op)
        i.setOneSideExtent(
            adsk.fusion.DistanceExtentDefinition.create(VI(dist)),
            adsk.fusion.ExtentDirections.PositiveExtentDirection,
        )
        if start:
            i.startExtent = adsk.fusion.OffsetStartDefinition.create(VI(start))
        f = ext.add(i)
        f.name = name
        return f

    def collect(*items):
        c = adsk.core.ObjectCollection.create()
        for item in items:
            c.add(item)
        return c

    def fillet(feature, r, name):
        """Round the four vertical edges of an extrusion."""
        edges = {}
        for face in feature.sideFaces:
            for e in face.edges:
                a, b = e.startVertex.geometry, e.endVertex.geometry
                if abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) < 1e-6:
                    edges[e.tempId] = e
        assert len(edges) == 4, len(edges)
        i = root.features.filletFeatures.createInput()
        i.edgeSetInputs.addConstantRadiusEdgeSet(collect(*edges.values()), VI(r), False)
        f = root.features.filletFeatures.add(i)
        f.name = name
        return f

    s = sketch("Plate outline")
    rect(s, -4.7, -2.45, 4.7, 2.45, "plate_w", "plate_l", "plate_w / 2", "plate_l / 2")
    plate = extrude(s.profiles.item(0), "plate_t", F.NewBodyFeatureOperation, "Plate")
    plate.bodies.item(0).name = "forearm_carrier"
    fillet(plate, "corner_r", "Plate corners")

    s = sketch("Strap slot")
    slot_x = "plate_w / 2 - slot_inset - slot_w / 2"
    rect(s, 3.925, -1.65, 4.275, 1.65, "slot_w", "slot_l", slot_x, "slot_l / 2")
    slot = extrude(s.profiles.item(0), "plate_t", F.CutFeatureOperation, "Strap slot cut")
    rounds = fillet(slot, "slot_r", "Slot corners")
    mirrors = root.features.mirrorFeatures
    mirror = mirrors.createInput(collect(slot, rounds), root.yZConstructionPlane)
    mirrors.add(mirror).name = "Mirror slot"

    s = sketch("Dock peg sketch")
    circle(s, 1.8, 1.8, 0.24, "peg_d", "dock_pitch / 2", "dock_pitch / 2")
    peg = extrude(s.profiles.item(0), "peg_h", F.JoinFeatureOperation, "Dock peg", "plate_t")
    ci = root.features.chamferFeatures.createInput2()
    tip = collect(peg.endFaces.item(0).edges.item(0))
    ci.chamferEdgeSets.addEqualDistanceChamferEdgeSet(tip, VI("peg_c"), False)
    chamfer = root.features.chamferFeatures.add(ci)
    chamfer.name = "Peg tip chamfer"
    patterns = root.features.rectangularPatternFeatures
    pi = patterns.createInput(
        collect(peg, chamfer),
        root.xConstructionAxis,
        VI("2"),
        VI("-dock_pitch"),
        adsk.fusion.PatternDistanceType.SpacingPatternDistanceType,
    )
    pi.setDirectionTwo(root.yConstructionAxis, VI("2"), VI("-dock_pitch"))
    patterns.add(pi).name = "Peg pattern 2x2"

    s = sketch("Screw holes")
    for x in (-2.1, 2.1):
        circle(s, x, 0, 0.145, "screw_d", "screw_pitch / 2")
    extrude(collect(*s.profiles), "plate_t", F.CutFeatureOperation, "Screw hole cut")

    assert root.bRepBodies.count == 1
    body = root.bRepBodies.item(0)
    print(f"volume {body.volume * 1000:.3f} mm^3, faces {body.faces.count}")
    assert abs(body.volume * 1000 - 15359.357) < 0.01 and body.faces.count == 40
    app.activeViewport.fit()
