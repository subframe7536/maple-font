import unittest
from pathlib import Path

from fontTools.designspaceLib import SourceDescriptor
from ufoLib2 import Font

from scripts.task.designspace.convert import _normalize_source_master_infos
from scripts.task.designspace.stabilize import (
    _collect_master_compatibility_errors,
    _strip_ligature_unicodes,
)


def master(name: str) -> SourceDescriptor:
    source = SourceDescriptor()
    source.font = Font()
    source.font.info.styleName = name
    return source


def outline(font: Font, name: str, points: int) -> None:
    pen = font.newGlyph(name).getPen()
    pen.moveTo((0, 0))
    for index in range(points - 1):
        pen.lineTo((index + 1, index % 2))
    pen.closePath()


class DesignspaceCompatibilityTests(unittest.TestCase):
    def test_reports_bad_contours_anchors_and_components_but_ignores_sparse_glyphs(
        self,
    ):
        regular, thin, bold = (master(name) for name in ("Regular", "Thin", "Bold"))
        for source, count, base in (
            (regular, 3, "A"),
            (thin, 4, "A"),
            (bold, 3, "B"),
        ):
            font = source.font
            assert font is not None
            outline(font, "contour", count)
            font.newGlyph("composite").getPen().addComponent(base, (1, 0, 0, 1, 0, 0))
            font.newGlyph("anchored").appendAnchor({"x": 0, "y": 0, "name": base})
            outline(font, "skipped", count)
            if source is thin:
                font.newGlyph("sparse")
            else:
                outline(font, "sparse", 3)
        assert regular.font is not None
        regular.font.lib["public.skipExportGlyphs"] = ["skipped"]

        reports = _collect_master_compatibility_errors([thin, regular, bold], regular)
        self.assertEqual(
            {report["glyph"]: report["details"] for report in reports},
            {
                "anchored": ["anchors"],
                "composite": ["component 0 base glyph: Thin=A, Regular=A, Bold=B"],
                "contour": ["contour 0 number of points"],
            },
        )

    def test_strips_unicodes_from_liga_suffix_glyphs(self) -> None:
        italic = master("Italic")
        assert italic.font is not None
        lig = italic.font.newGlyph("f_f.liga")
        lig.unicodes = [0xFB00]
        alt = italic.font.newGlyph("f_f.liga.ss06")
        alt.unicodes = [0xE000]
        regular = italic.font.newGlyph("f")
        regular.unicodes = [0x0066]

        _strip_ligature_unicodes([italic])

        self.assertEqual(lig.unicodes, [])
        self.assertEqual(alt.unicodes, [0xE000])
        self.assertEqual(regular.unicodes, [0x0066])

    def test_backfills_vendor_id_when_missing_or_blank(self) -> None:
        missing = master("Regular")
        blank = master("Bold")
        preset = master("Thin")
        for source in (missing, blank, preset):
            assert source.font is not None
            source.font.info.unitsPerEm = 1000
            outline(source.font, "H", 4)
        assert missing.font is not None
        assert blank.font is not None
        assert preset.font is not None
        missing.font.info.openTypeOS2VendorID = None
        blank.font.info.openTypeOS2VendorID = "    "
        preset.font.info.openTypeOS2VendorID = "TEST"

        _normalize_source_master_infos(
            [missing, blank, preset], missing, Path("MapleMono[wght].glyphs")
        )

        self.assertEqual(missing.font.info.openTypeOS2VendorID, "SUBF")
        self.assertEqual(blank.font.info.openTypeOS2VendorID, "SUBF")
        self.assertEqual(preset.font.info.openTypeOS2VendorID, "TEST")
