from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fontTools import cffLib
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from scripts import in_browser


def _box(
    pen: TTGlyphPen | T2CharStringPen,
    x_min: int,
    y_min: int,
    x_max: int,
    y_max: int,
) -> None:
    pen.moveTo((x_min, y_min))
    pen.lineTo((x_min, y_max))
    pen.lineTo((x_max, y_max))
    pen.lineTo((x_max, y_min))
    pen.closePath()


def _build_font() -> bytes:
    glyph_order = [".notdef", "z", "z.cv10", "bar"]
    z_pen = TTGlyphPen(None)
    _box(z_pen, 50, 0, 550, 500)
    bar_pen = TTGlyphPen(None)
    _box(bar_pen, 100, 200, 500, 260)
    cv10_pen = TTGlyphPen(dict.fromkeys(("z", "bar")))
    cv10_pen.addComponent("z", (1, 0, 0, 1, 0, 0))
    cv10_pen.addComponent("bar", (1, 0, 0, 1, 0, 0))

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({ord("z"): "z"})
    builder.setupGlyf(
        {
            ".notdef": TTGlyphPen(None).glyph(),
            "z": z_pen.glyph(),
            "z.cv10": cv10_pen.glyph(),
            "bar": bar_pen.glyph(),
        }
    )
    builder.setupHorizontalMetrics(dict.fromkeys(glyph_order, (600, 50)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Freeze Test", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    addOpenTypeFeaturesFromString(
        builder.font, "feature cv10 { sub z by z.cv10; } cv10;"
    )
    buffer = BytesIO()
    builder.font.save(buffer)
    return buffer.getvalue()


def _build_cff_otf(*, cff2: bool = False) -> bytes:
    glyph_order = [".notdef", "zero", "zero.zero"]
    notdef_pen = (
        T2CharStringPen(None, None, CFF2=True) if cff2 else T2CharStringPen(600, None)
    )
    zero_pen = (
        T2CharStringPen(None, None, CFF2=True) if cff2 else T2CharStringPen(600, None)
    )
    _box(zero_pen, 50, 0, 550, 700)
    slashed_pen = (
        T2CharStringPen(None, None, CFF2=True) if cff2 else T2CharStringPen(700, None)
    )
    _box(slashed_pen, 50, 0, 650, 700)
    _box(slashed_pen, 150, 100, 550, 600)

    builder = FontBuilder(1000, isTTF=False)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({ord("0"): "zero"})
    builder.setupHorizontalMetrics(
        {".notdef": (600, 0), "zero": (600, 50), "zero.zero": (700, 50)}
    )
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Freeze OTF", "styleName": "Regular"})
    builder.setupOS2()
    charstrings = {
        ".notdef": notdef_pen.getCharString(),
        "zero": zero_pen.getCharString(),
        "zero.zero": slashed_pen.getCharString(),
    }
    if cff2:
        builder.setupCFF2(charstrings)
    else:
        builder.setupCFF(
            "FreezeOTF-Regular",
            {},
            charstrings,
            {"defaultWidthX": 600, "nominalWidthX": 600},
        )
    builder.setupPost(keepGlyphNames=True)
    addOpenTypeFeaturesFromString(
        builder.font, "feature zero { sub zero by zero.zero; } zero;"
    )
    buffer = BytesIO()
    builder.font.save(buffer)
    return buffer.getvalue()


def _build_cid_cff_otf() -> bytes:
    glyph_order = [".notdef", "cid00001", "cid00002"]
    notdef_pen = T2CharStringPen(600, None)
    old_pen = T2CharStringPen(600, None)
    _box(old_pen, 50, 0, 550, 500)
    new_pen = T2CharStringPen(1200, None)
    _box(new_pen, 100, 0, 1100, 700)

    builder = FontBuilder(1000, isTTF=False)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({ord("0"): "cid00001"})
    builder.setupHorizontalMetrics(
        {".notdef": (600, 0), "cid00001": (600, 50), "cid00002": (1200, 100)}
    )
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Freeze CID", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.setupCFF(
        "FreezeCID-Regular",
        {},
        {
            ".notdef": notdef_pen.getCharString(),
            "cid00001": old_pen.getCharString(),
            "cid00002": new_pen.getCharString(),
        },
        {},
    )

    top_dict = builder.font["CFF "].cff.topDictIndex[0]
    top_dict.ROS = ("Adobe", "Identity", 0)
    top_dict.rawDict.pop("Private", None)
    del top_dict.Private

    def _make_font_dict(
        **private_items: object,
    ) -> tuple[cffLib.FontDict, cffLib.PrivateDict]:
        private = cffLib.PrivateDict()
        for key, value in private_items.items():
            setattr(private, key, value)
        font_dict = cffLib.FontDict()
        for key, value in (
            ("FontMatrix", [0.001, 0, 0, 0.001, 0, 0]),
            ("Private", private),
        ):
            setattr(font_dict, key, value)
        return font_dict, private

    fd0, priv0 = _make_font_dict(defaultWidthX=600, nominalWidthX=600)
    subrs1 = cffLib.SubrsIndex()
    fd1, priv1 = _make_font_dict(defaultWidthX=1000, nominalWidthX=900, Subrs=subrs1)
    subrs1.append(
        cffLib.psCharStrings.T2CharString(
            program=[
                100,
                0,
                "rmoveto",
                1000,
                "hlineto",
                700,
                "vlineto",
                -1000,
                "hlineto",
                "return",
            ],
            private=priv1,
            globalSubrs=top_dict.GlobalSubrs,
        )
    )

    fd_array = cffLib.FDArrayIndex()
    fd_array.append(fd0)
    fd_array.append(fd1)
    top_dict.FDArray = fd_array

    fd_select = cffLib.FDSelect()
    fd_select.format = 0
    fd_select.gidArray = [0, 0, 1]
    top_dict.FDSelect = fd_select

    top_dict.CharStrings = cffLib.CharStrings(
        None, glyph_order, top_dict.GlobalSubrs, None, fd_select, fd_array
    )
    notdef_cs = notdef_pen.getCharString(globalSubrs=top_dict.GlobalSubrs)
    notdef_cs.private = priv0
    old_cs = old_pen.getCharString(globalSubrs=top_dict.GlobalSubrs)
    old_cs.private = priv0
    top_dict.CharStrings[".notdef"] = notdef_cs
    top_dict.CharStrings["cid00001"] = old_cs
    top_dict.CharStrings["cid00002"] = cffLib.psCharStrings.T2CharString(
        program=[300, -107, "callsubr", "endchar"],
        private=priv1,
        globalSubrs=top_dict.GlobalSubrs,
    )
    addOpenTypeFeaturesFromString(
        builder.font, "feature zero { sub cid00001 by cid00002; } zero;"
    )
    buffer = BytesIO()
    builder.font.save(buffer)
    return buffer.getvalue()


def _patch_in_zip(font_name: str, font_data: bytes, config: dict[str, str]) -> TTFont:
    with tempfile.TemporaryDirectory() as temp_dir:
        zip_path = Path(temp_dir) / "input.zip"
        target_path = Path(temp_dir) / "output.zip"
        with ZipFile(zip_path, "w") as zip_file:
            zip_file.writestr(font_name, font_data)

        in_browser.main(str(zip_path), str(target_path), config)

        with ZipFile(target_path) as zip_file:
            return TTFont(BytesIO(zip_file.read(font_name)))


def _decomposed(font: TTFont, glyph_name: str) -> list:
    glyph_set = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    return pen.value


class InBrowserFreezeTest(unittest.TestCase):
    def test_freeze_composite_referencing_source_glyph(self) -> None:
        font_data = _build_font()
        frozen = _patch_in_zip("FreezeTest-Regular.ttf", font_data, {"cv10": "1"})

        glyph = frozen["glyf"]["z"]
        self.assertFalse(
            glyph.isComposite()
            and any(component.glyphName == "z" for component in glyph.components)
        )
        self.assertEqual(
            _decomposed(frozen, "z"), _decomposed(TTFont(BytesIO(font_data)), "z.cv10")
        )

    def test_freeze_cff_otf_font(self) -> None:
        font_data = _build_cff_otf()
        original = TTFont(BytesIO(font_data))
        frozen = _patch_in_zip("FreezeOTF-Regular.otf", font_data, {"zero": "1"})

        self.assertEqual(
            _decomposed(frozen, "zero"), _decomposed(original, "zero.zero")
        )
        self.assertEqual(frozen["hmtx"]["zero"], original["hmtx"]["zero.zero"])
        self.assertEqual(frozen.getGlyphSet()["zero"].width, 700)

    def test_freeze_cff2_otf_font(self) -> None:
        font_data = _build_cff_otf(cff2=True)
        original = TTFont(BytesIO(font_data))
        frozen = _patch_in_zip("FreezeCFF2-Regular.otf", font_data, {"zero": "1"})

        self.assertEqual(
            _decomposed(frozen, "zero"), _decomposed(original, "zero.zero")
        )
        self.assertEqual(frozen["hmtx"]["zero"], original["hmtx"]["zero.zero"])

    def test_freeze_cid_keyed_cff_otf_updates_fdselect(self) -> None:
        font_data = _build_cid_cff_otf()
        original = TTFont(BytesIO(font_data))
        frozen = _patch_in_zip("FreezeCID-Regular.otf", font_data, {"zero": "1"})

        self.assertEqual(frozen["CFF "].cff.topDictIndex[0].FDSelect[1], 1)
        self.assertEqual(
            _decomposed(frozen, "cid00001"), _decomposed(original, "cid00002")
        )
        self.assertEqual(frozen.getGlyphSet()["cid00001"].width, 1200)


if __name__ == "__main__":
    unittest.main()
