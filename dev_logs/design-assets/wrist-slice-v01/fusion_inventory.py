import adsk.cam
import adsk.core


def walk(lib, root, getter):
    yield from (getter(root) or [])
    for u in lib.childFolderURLs(root) or []:
        yield from walk(lib, u, getter)


def run(context):
    lib = adsk.cam.CAMManager.get().libraryManager
    loc = adsk.cam.LibraryLocations.Fusion360LibraryLocation
    m = lib.machineLibrary
    print(
        "Machines",
        [
            (x.vendor, x.model)
            for x in walk(m, m.urlByLocation(loc), m.childMachines)
            if "bambu" in (x.vendor + " " + x.model).lower() or "generic fff" in x.model.lower()
        ],
    )
    p = lib.printSettingLibrary
    print(
        "Presets",
        [
            x.name
            for x in walk(p, p.urlByLocation(loc), p.childPrintSettings)
            if any(k in x.name.lower() for k in ("tpu", "flex", "pla", "bambu"))
        ],
    )
