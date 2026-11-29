import adsk.cam
import adsk.core
import adsk.fusion


def run(context):
    app = adsk.core.Application.get()
    print([(d.name, str(d == app.activeDocument)) for d in app.documents])
    print([p.productType for p in app.activeDocument.products])
    lib = adsk.cam.CAMManager.get().libraryManager
    for name in ("machineLibrary", "printSettingLibrary"):
        o = getattr(lib, name)
        loc = adsk.cam.LibraryLocations.Fusion360LibraryLocation
        q = [o.urlByLocation(loc)]
        while q:
            u = q.pop()
            q.extend(o.childFolderURLs(u) or [])
            vals = o.childMachines(u) if name == "machineLibrary" else o.childPrintSettings(u)
            print(
                name, [(getattr(x, "model", ""), getattr(x, "name", "")) for x in vals or []][:100]
            )
