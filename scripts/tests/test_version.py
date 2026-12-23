import unittest

from scripts.utils.version import resolve_build_version


class BuildVersionTest(unittest.TestCase):
    def test_resolves_project_font_and_beta_versions_together(self) -> None:
        version = resolve_build_version("v8.0-beta.2", "8.004")

        self.assertEqual(version.tag, "v8.0-beta.2")
        self.assertEqual(version.project, "8.0")
        self.assertEqual(version.font, "8.004")
        self.assertEqual(version.font_str, "Version 8.004")
        self.assertEqual(version.beta, "beta.2")

    def test_derives_font_version_when_not_configured(self) -> None:
        version = resolve_build_version("v8.2")

        self.assertEqual(version.font, "8.200")
        self.assertIsNone(version.beta)


if __name__ == "__main__":
    unittest.main()
