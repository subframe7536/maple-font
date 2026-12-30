import unittest

from scripts.utils.version import (
    project_version_from_font_version,
    resolve_build_version,
)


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

        self.assertEqual(version.font, "8.020")
        self.assertIsNone(version.beta)

    def test_two_digit_minor_and_patch(self) -> None:
        for tag, expected in [
            ("v8.9", "8.090"),
            ("v8.10", "8.100"),
            ("v8.99-beta.3", "8.993"),
        ]:
            version = resolve_build_version(tag)
            self.assertEqual(version.font, expected)
            self.assertEqual(
                project_version_from_font_version(expected), version.project
            )
        with self.assertRaises(ValueError):
            resolve_build_version("v8.100")


if __name__ == "__main__":
    unittest.main()
