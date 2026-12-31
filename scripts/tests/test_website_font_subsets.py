import json
import unittest

from website.scripts.build_fonts import (
    LOCALE_CODE_TO_REGION,
    WEBSITE_DIR,
    scan_shared_codepoints,
)


class WebsiteFontSubsetTest(unittest.TestCase):
    def test_hero_glyphs_are_collected_in_their_rendered_region(self) -> None:
        hero_glyphs = json.loads(
            (WEBSITE_DIR / "src" / "data" / "hero-cjk-glyphs.json").read_text(
                encoding="utf-8"
            )
        )
        shared = scan_shared_codepoints()
        for region, glyphs in hero_glyphs.items():
            with self.subTest(region=region):
                self.assertTrue(
                    set(map(ord, glyphs)) <= set(shared[LOCALE_CODE_TO_REGION[region]])
                )
