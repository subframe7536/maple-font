import unittest
from unittest.mock import patch

from scripts.cjk.resolver import CJKBaseResolver
from scripts.pipeline.selection import cjk_outputs
from scripts.tests.helpers import resolve


class StaticBaseOrderTest(unittest.TestCase):
    """local static, remote static, local variable, remote variable, then rebuild."""

    def setUp(self) -> None:
        self.cfg = resolve("--cjk", "jp", "--format", "ttf")
        (self.output,) = cjk_outputs(self.cfg)
        self.entry = self.output.entry
        self.resolver = CJKBaseResolver(self.cfg)
        self.calls: list[str] = []

    def run_resolver(
        self, *, local_variable: bool, local_archive: bool, remote_archive: bool
    ):
        store = self.resolver.archive_store

        def static(*_args, remote, **_kwargs):
            self.calls.append("remote-static" if remote else "local-static")
            return False

        def variable(_entry, *, remote):
            self.calls.append("remote-variable" if remote else "local-variable-archive")
            return remote_archive if remote else local_archive

        def local(_entry, styles=None):
            self.calls.append("local-static" if styles else "local-variable")
            return local_variable if styles is None else False

        with (
            patch.object(store, "install_static_base", side_effect=static),
            patch.object(store, "ensure_variable_base", side_effect=variable),
            patch.object(self.resolver, "_local", side_effect=local),
            patch.object(self.resolver, "_build_variable") as rebuild,
            patch(
                "scripts.cjk.resolver.instantiate_cjk_static_from_variable"
            ) as instantiate,
        ):
            result = self.resolver.resolve_static_base(self.entry, ["Regular"])
        return result, rebuild, instantiate

    def test_falls_through_every_source_in_order(self) -> None:
        result, rebuild, instantiate = self.run_resolver(
            local_variable=False, local_archive=False, remote_archive=False
        )
        self.assertEqual(
            self.calls,
            [
                "local-static",
                "local-static",
                "remote-static",
                "local-variable",
                "local-variable-archive",
                "remote-variable",
            ],
        )
        self.assertEqual(result.source_kind, "source-rebuild")
        rebuild.assert_called_once()
        instantiate.assert_called_once()

    def test_local_variable_wins_before_any_variable_download(self) -> None:
        result, rebuild, _ = self.run_resolver(
            local_variable=True, local_archive=True, remote_archive=True
        )
        self.assertEqual(result.source_kind, "local-variable")
        self.assertNotIn("remote-variable", self.calls)
        rebuild.assert_not_called()

    def test_remote_variable_is_the_last_download(self) -> None:
        result, _, _ = self.run_resolver(
            local_variable=False, local_archive=False, remote_archive=True
        )
        self.assertEqual(result.source_kind, "remote-variable")


if __name__ == "__main__":
    unittest.main()
