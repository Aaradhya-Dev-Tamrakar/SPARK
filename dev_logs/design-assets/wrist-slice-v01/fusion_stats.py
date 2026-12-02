import adsk.cam
import adsk.core


def run(context):
    a = adsk.core.Application.get()
    c = adsk.cam.CAM.cast(a.activeDocument.products.itemByProductType("CAMProductType"))
    s = c.setups.itemByName("SPARK v01 - native FFF comparison")
    op = next(x for x in s.operations if x.strategy == "additive_buildstyle")
    a.userInterface.activeSelections.clear()
    a.userInterface.activeSelections.add(op)
    a.userInterface.commandDefinitions.itemById("IronAdditiveShowPrintStatistics").execute()
