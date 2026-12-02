import adsk.cam
import adsk.core
import adsk.fusion


def run(context):
    app = adsk.core.Application.get()
    doc = app.activeDocument
    design = adsk.fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
    bodies = list(design.rootComponent.bRepBodies)
    for occ in design.rootComponent.allOccurrences:
        bodies.extend(occ.bRepBodies)
    assert len(bodies) == 1 and bodies[0].isSolid
    b = bodies[0].boundingBox
    size = [round((getattr(b.maxPoint, k) - getattr(b.minPoint, k)) * 10, 3) for k in "xyz"]
    assert size == [36, 27, 6], size
    print(doc.name, "mm", size)
    app.userInterface.workspaces.itemById("CAMEnvironment").activate()
    cam = adsk.cam.CAM.cast(doc.products.itemByProductType("CAMProductType"))
    libs = adsk.cam.CAMManager.get().libraryManager
    loc = adsk.cam.LibraryLocations.Fusion360LibraryLocation
    ml, pl = libs.machineLibrary, libs.printSettingLibrary
    ms = ml.childMachines(ml.urlByLocation(loc))
    print(
        "Bambu",
        [
            (x.vendor, x.model)
            for x in ms
            if "bambu" in (x.vendor + " " + x.model).lower() or x.model == "A1"
        ],
    )
    machine = next((x for x in ms if "bambu" in x.vendor.lower() and x.model.strip() == "A1"), None)
    machine = machine or next(x for x in ms if x.model == "Generic FFF Machine")
    preset = next(
        x for x in pl.childPrintSettings(pl.urlByLocation(loc)) if x.name == "PLA (Direct Drive)"
    )
    si = cam.setups.createInput(adsk.cam.OperationTypes.AdditiveOperation)
    si.name = "SPARK v01 - native FFF comparison"
    si.models = bodies
    si.machine = machine
    si.printSetting = preset
    setup = cam.setups.add(si)
    print(setup.name, setup.machine.model, setup.printSetting.name)
    print([(op.name, op.strategy) for op in setup.operations])
    print([key for key in dir(adsk.cam.PrintSettingItemTypes) if key.endswith("Type")])
