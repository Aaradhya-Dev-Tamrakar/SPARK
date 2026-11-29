import adsk.cam
import adsk.core


def run(context):
    a = adsk.core.Application.get()
    c = adsk.cam.CAM.cast(a.activeDocument.products.itemByProductType("CAMProductType"))
    p = c.setups.item(0).printSetting
    print(
        "general",
        [(x.name, x.expression) for x in p.parameters(adsk.cam.PrintSettingItemTypes.GENERAL)],
    )
    item = p.getDefaultPrintSettingItem()
    print("item", [k for k in dir(item) if not k.startswith("_")])
    print("body", [(x.name, x.expression) for x in item.parameters])
