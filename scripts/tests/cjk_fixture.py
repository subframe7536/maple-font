from pathlib import Path

from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    SourceDescriptor,
)
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.varLib import build as build_vf

from scripts.tests.helpers import scratch


def _build_master_ttf(path: Path, *, weight: int, x_min: int) -> None:
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "uni4E01"])
    fb.setupCharacterMap({0x4E01: "uni4E01"})
    pen_notdef = TTGlyphPen(None)
    pen_notdef.moveTo((100, 0))
    pen_notdef.lineTo((100, 700))
    pen_notdef.lineTo((500, 700))
    pen_notdef.lineTo((500, 0))
    pen_notdef.closePath()

    pen_ding = TTGlyphPen(None)
    width = 300
    pen_ding.moveTo((x_min, 100))
    pen_ding.lineTo((x_min, 700))
    pen_ding.lineTo((x_min + width, 700))
    pen_ding.lineTo((x_min + width, 100))
    pen_ding.closePath()

    fb.setupGlyf({".notdef": pen_notdef.glyph(), "uni4E01": pen_ding.glyph()})
    fb.setupHorizontalMetrics({".notdef": (600, 100), "uni4E01": (1000, x_min)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "TinyCJK", "styleName": f"W{weight}"})
    fb.setupOS2(usWeightClass=weight)
    fb.setupPost()
    fb.save(path)


def write_tiny_cjk_vf(
    target: Path, *, light_x: int, regular_x: int, bold_x: int
) -> None:
    with scratch() as tmp:
        root = Path(tmp)
        masters = (
            (100, light_x, root / "w100.ttf"),
            (400, regular_x, root / "w400.ttf"),
            (900, bold_x, root / "w900.ttf"),
        )
        for weight, x_min, master_path in masters:
            _build_master_ttf(master_path, weight=weight, x_min=x_min)

        ds = DesignSpaceDocument()
        axis = AxisDescriptor()
        axis.tag = "wght"
        axis.name = "Weight"
        axis.minimum = 100
        axis.default = 400
        axis.maximum = 900
        ds.addAxis(axis)
        for weight, _x_min, master_path in masters:
            src = SourceDescriptor()
            src.path = str(master_path)
            src.familyName = "TinyCJK"
            src.styleName = f"W{weight}"
            src.location = {"Weight": weight}
            ds.addSource(src)
        vf, _, _ = build_vf(ds)
        target.parent.mkdir(parents=True, exist_ok=True)
        vf.save(target)
        vf.close()
