import time

import adsk
import adsk.cam
import adsk.core


def wait(cam, op):
    f = cam.generateToolpath(op)
    deadline = time.monotonic() + 25
    while not f.isGenerationCompleted and time.monotonic() < deadline:
        adsk.doEvents()
        time.sleep(0.10)
    print(op.name, f.isGenerationCompleted, op.hasError, op.error, op.warning)
    assert f.isGenerationCompleted and not op.hasError


def run(context):
    a = adsk.core.Application.get()
    cam = adsk.cam.CAM.cast(a.activeDocument.products.itemByProductType("CAMProductType"))
    s = cam.setups.itemByName("SPARK v01 - native FFF comparison")
    assert s.machine.model == "A1"
    p = s.printSetting
    g = p.parameters(adsk.cam.PrintSettingItemTypes.GENERAL)
    body = p.getDefaultPrintSettingItem().parameters

    def change(table, values):
        for name, expression in values.items():
            x = table.itemByName("prm_" + name)
            x.expression = expression
            print(name, x.expression)

    change(
        g,
        {"layer_height": "0.2", "always_retract_between_layers": "false", "prime_enabled": "false"},
    )
    change(
        body,
        {
            "num_perimeters": "3",
            "num_bottom_shells": "4",
            "extruder_temps_0": "225",
            "first_layer_temps_0": "225",
            "retraction_lengths_0": "0",
            "speed_perimeters_internal": "25",
            "speed_perimeters_external": "20",
            "speed_sparse_infill": "25",
            "speed_solid_infill": "25",
            "speed_first_layer_multiplier": "0.8",
            "grp_print_bed_adhesion_mutex_subgroups": "'Skirt'",
            "skirt_loops": "1",
            "skirt_distance": "6",
        },
    )
    s.printSetting = p
    arrange = next((o for o in s.operations if o.strategy == "additive_arrange"), None)
    if not arrange:
        arrange = s.operations.add(s.operations.createInput("additive_arrange"))
    arrange.parameters.itemByName("arrange_arrangement_type").value.value = "Pack2D"
    arrange.parameters.itemByName("arrange_platform_clearance").value.value = 0
    wait(cam, arrange)
    op = next(o for o in s.operations if o.strategy == "additive_buildstyle")
    wait(cam, op)
    print("toolpath", op.hasToolpath)
    print(
        "generated keys",
        [k for k in dir(adsk.cam.GeneratedDataType) if "Additiv" in k or "Stat" in k or "FFF" in k],
    )
    print(
        "stat commands",
        [
            (x.id, x.name)
            for x in a.userInterface.commandDefinitions
            if ("print statistics" in x.name.lower() or "additivestat" in x.id.lower())
        ],
    )
