import os
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import variable_paths
from scripts.cjk.resolver import CJKBaseResolver
from scripts.pipeline.selection import cjk_outputs
from scripts.tests.helpers import resolve, scratch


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


class CJKBaseConfigCacheTest(unittest.TestCase):
    def test_changing_source_masters_invalidates_local_bases(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            out_dir = root / "cjk-out"
            source_path = root / "source.ttf"
            feature_path = root / "feature.ttf"
            old_ns = time.time_ns() - 60 * 10**9
            for path in (source_path, feature_path):
                path.write_bytes(b"src")
                os.utime(path, ns=(old_ns, old_ns))

            cfg = resolve("--cjk", "jp", "--format", "ttf", "--no-nf")
            (output,) = cjk_outputs(cfg)
            base_config = replace(
                output.entry.build_config,
                feature_font_path=feature_path,
                output=replace(output.entry.build_config.output, dir=out_dir),
                source=replace(
                    output.entry.build_config.source,
                    path=source_path,
                    masters={
                        100: {"wght": 200.0},
                        400: {"wght": 400.0},
                        800: {"wght": 700.0},
                    },
                ),
            )
            entry_a = replace(
                output.entry,
                build_config=base_config,
                is_builtin=False,
                preset_id=None,
                preset_spec=None,
            )
            entry_b = replace(
                entry_a,
                build_config=replace(
                    base_config,
                    source=replace(
                        base_config.source,
                        masters={
                            100: {"wght": 100.0},
                            400: {"wght": 400.0},
                            800: {"wght": 900.0},
                        },
                    ),
                ),
            )

            def fake_build(build_cfg, *_args, **_kwargs) -> Path:
                for path in variable_paths(build_cfg):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(repr(build_cfg.source.masters).encode())
                return build_cfg.source.path

            def fake_instantiate(
                build_cfg, *_args, required_styles=None, **_kwargs
            ) -> Path:
                static_dir = static_base_dir(build_cfg)
                static_dir.mkdir(parents=True, exist_ok=True)
                prefix = build_cfg.naming.static_file_prefix
                for style in required_styles or ():
                    (static_dir / f"{prefix}-{style}.ttf").write_bytes(
                        repr(build_cfg.source.masters).encode()
                    )
                return static_dir

            resolver = CJKBaseResolver(cfg)
            with (
                patch(
                    "scripts.cjk.resolver.build_cjk_fonts", side_effect=fake_build
                ) as build,
                patch(
                    "scripts.cjk.resolver.instantiate_cjk_static_from_variable",
                    side_effect=fake_instantiate,
                ) as instantiate,
            ):
                resolver.resolve_static_base(entry_a, ["Regular"])
                resolver.resolve_static_base(entry_a, ["Regular"])
                self.assertEqual(build.call_count, 1)
                self.assertEqual(instantiate.call_count, 1)
                resolver.resolve_static_base(entry_b, ["Regular"])
                self.assertEqual(build.call_count, 2)
                self.assertEqual(instantiate.call_count, 2)


if __name__ == "__main__":
    unittest.main()
