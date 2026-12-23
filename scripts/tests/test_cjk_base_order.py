import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.cjk.cache import (
    variable_paths,
    write_variable_hash,
)
from scripts.cjk.config.models import CJKDownloadConfig
from scripts.cjk.resolver import CJKBaseResolver
from scripts.pipeline.selection import cjk_outputs
from scripts.tests.helpers import resolve, scratch
from scripts.utils.downloads import resolve_cached_download
from scripts.utils.hashing import hash_file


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
    def test_custom_source_and_generator_invalidate_final_and_base(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            cfg = resolve("--cjk", "jp", "--format", "ttf", "--no-nf")
            (output,) = cjk_outputs(cfg)
            template = output.entry.build_config
            source = root / "source.ttf"
            source.write_bytes(b"original")
            feature = root / "feature.ttf"
            feature.write_bytes(b"feature")
            config = replace(
                template,
                source=replace(template.source, path=source, download=None),
                output=replace(template.output, dir=root),
                feature_font_path=feature,
            )
            output.entry = replace(output.entry, build_config=config, is_builtin=False)
            for base in variable_paths(config):
                base.write_bytes(b"base")
            resolver = CJKBaseResolver(cfg)
            self.assertTrue(resolver._local(output.entry))
            self.assertFalse(output.force_rebuild())

            future = time.time_ns() + 60 * 10**9
            with patch("scripts.cjk.resolver.base_code_mtime", return_value=future):
                self.assertFalse(CJKBaseResolver(cfg)._local(output.entry))

    def test_managed_source_reuse_checks_digest_and_actual_origin(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            cfg = resolve("--cjk", "jp", "--format", "variable", "--no-nf")
            (output,) = cjk_outputs(cfg)
            template = output.entry.build_config
            remote = root / "remote.ttf"
            remote.write_bytes(b"verified source")
            url, target = remote.as_uri(), root / "nominal.ttf"
            # No source at target, only the origin/digest managed blob.
            for pin in (None, hash_file(remote)):
                with self.subTest(pin=pin):
                    resolve_cached_download("source", target, url, expected_sha256=pin)
                    self.assertFalse(target.exists())
                    source = replace(
                        template.source,
                        path=target,
                        download=CJKDownloadConfig(url, sha256=pin),
                    )
                    config = replace(
                        template,
                        source=source,
                        output=replace(template.output, dir=root),
                        feature_font_path=remote,
                    )
                    custom = replace(
                        output.entry, build_config=config, is_builtin=False
                    )
                    output.entry = custom
                    for base in variable_paths(config):
                        base.write_bytes(b"base")
                    resolver = CJKBaseResolver(cfg)
                    self.assertTrue(resolver._local(custom))
                    self.assertFalse(output.force_rebuild())

                    # No cache: only a preset matching its published digest can bypass the build.
                    uncached = CJKBaseResolver(
                        replace(cfg, behavior=replace(cfg.behavior, cache=False))
                    )
                    write_variable_hash(config)
                    self.assertFalse(uncached._local(custom))
                    self.assertTrue(uncached._local(replace(custom, is_builtin=True)))


if __name__ == "__main__":
    unittest.main()
