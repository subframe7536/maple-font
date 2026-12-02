from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from scripts import in_browser


def _box(pen: TTGlyphPen, x_min: int, y_min: int, x_max: int, y_max: int) -> None:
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


def _decomposed(font: TTFont, glyph_name: str) -> list:
    glyph_set = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    return pen.value


class InBrowserFreezeTest(unittest.TestCase):
    def test_freeze_composite_referencing_source_glyph(self) -> None:
        font_data = _build_font()
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = Path(temp_dir) / "input.zip"
            target_path = Path(temp_dir) / "output.zip"
            with ZipFile(zip_path, "w") as zip_file:
                zip_file.writestr("FreezeTest-Regular.ttf", font_data)

            in_browser.main(str(zip_path), str(target_path), {"cv10": "1"})

            with ZipFile(target_path) as zip_file:
                frozen = TTFont(BytesIO(zip_file.read("FreezeTest-Regular.ttf")))

        glyph = frozen["glyf"]["z"]
        self.assertFalse(
            glyph.isComposite()
            and any(component.glyphName == "z" for component in glyph.components)
        )
        self.assertEqual(
            _decomposed(frozen, "z"), _decomposed(TTFont(BytesIO(font_data)), "z.cv10")
        )


if __name__ == "__main__":
    unittest.main()
