import os
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.cjk.archive import variable_paths, write_variable_hash
from scripts.cjk.assets import static_base_dir
from scripts.cjk.config.models import CJKDownloadConfig
from scripts.pipeline.cache import BuildCache
from scripts.pipeline.format.cjk.base import (
    CJKBaseResolver,
    CJKDigestMemo,
    archive_base_key,
    local_variable_base_key,
    resolve_cjk_base_state,
    variable_base_cache_name,
)
from scripts.pipeline.selection import OutputPlanner, cjk_outputs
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
                "scripts.pipeline.format.cjk.base.instantiate_cjk_static_from_variable"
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
    def setUp(self) -> None:
        tmp = scratch()
        self.addCleanup(tmp.cleanup)
        self.cache_path = Path(tmp.name) / "build-cache.json"
        patcher = patch("scripts.pipeline.cache.CACHE_FILE", self.cache_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _record_local_vf(self, cache: BuildCache, config) -> str:
        key = local_variable_base_key(config, memo=CJKDigestMemo(), refresh=True)
        assert key is not None
        name = variable_base_cache_name(config)
        cache.persist_records({name: key}, {name: list(variable_paths(config))})
        return key

    def test_changing_source_masters_invalidates_local_bases(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            out_dir = root / "cjk-out"
            source_path = root / "source.ttf"
            feature_path = root / "feature.ttf"
            source_path.write_bytes(b"src")
            feature_path.write_bytes(b"feat")

            cfg = resolve("--cjk", "jp", "--format", "ttf", "--no-nf")
            (output,) = cjk_outputs(cfg)
            base_config = replace(
                output.entry.build_config,
                feature_font_path=feature_path,
                output=replace(output.entry.build_config.output, dir=out_dir),
                source=replace(
                    output.entry.build_config.source,
                    path=source_path,
                    download=None,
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

            resolver = CJKBaseResolver(cfg, cache=BuildCache(cfg))
            with (
                patch(
                    "scripts.pipeline.format.cjk.base.build_cjk_fonts",
                    side_effect=fake_build,
                ) as build,
                patch(
                    "scripts.pipeline.format.cjk.base.instantiate_cjk_static_from_variable",
                    side_effect=fake_instantiate,
                ) as instantiate,
            ):
                resolver.resolve_static_base(entry_a, ["Regular"])
                resolver.resolve_static_base(entry_a, ["Regular"])
                self.assertEqual(build.call_count, 1)
                self.assertEqual(instantiate.call_count, 1)
                resolver.resolve_static_base(entry_b, ["Regular"])
                resolver.resolve_static_base(entry_b, ["Regular"])
                self.assertEqual(build.call_count, 2)
                self.assertEqual(instantiate.call_count, 2)

    def test_custom_source_feature_code_and_tools_invalidate_final_and_base(
        self,
    ) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            cfg = resolve("--cjk", "jp", "--cjk-variable", "--no-nf")
            (output,) = cjk_outputs(cfg)
            template = output.entry.build_config
            source = root / "source.ttf"
            source.write_bytes(b"original")
            feature = root / "feature.ttf"
            feature.write_bytes(b"feature1")
            config = replace(
                template,
                source=replace(template.source, path=source, download=None),
                output=replace(template.output, dir=root),
                feature_font_path=feature,
            )
            entry = replace(
                output.entry,
                build_config=config,
                is_builtin=False,
                preset_id=None,
                preset_spec=None,
            )
            output.entry = entry
            for base in variable_paths(config):
                base.write_bytes(b"base")

            cache = BuildCache(cfg)
            key_initial = self._record_local_vf(cache, config)
            resolver = CJKBaseResolver(cfg, cache=cache)
            self.assertTrue(resolver._local(entry))
            self.assertFalse(output.force_rebuild())
            self.assertTrue(output.base_state(cache).ready)

            # Same-size, same-mtime source replacement invalidates both layers.
            src_stat = source.stat()
            source.write_bytes(b"modified")
            os.utime(source, ns=(src_stat.st_atime_ns, src_stat.st_mtime_ns))
            fresh_cache = BuildCache(cfg)
            self.assertFalse(CJKBaseResolver(cfg, cache=fresh_cache)._local(entry))
            self.assertFalse(output.base_state(fresh_cache).ready)
            self.assertNotEqual(
                local_variable_base_key(config, memo=CJKDigestMemo()), key_initial
            )

            # Re-record, then replace feature font keeping size and mtime.
            key_after_source = self._record_local_vf(fresh_cache, config)
            feat_stat = feature.stat()
            feature.write_bytes(b"feature2")
            os.utime(feature, ns=(feat_stat.st_atime_ns, feat_stat.st_mtime_ns))
            feat_cache = BuildCache(cfg)
            self.assertFalse(CJKBaseResolver(cfg, cache=feat_cache)._local(entry))
            self.assertFalse(output.base_state(feat_cache).ready)
            self.assertNotEqual(
                local_variable_base_key(config, memo=CJKDigestMemo()), key_after_source
            )

            # Re-record, then change generator code digest.
            self._record_local_vf(feat_cache, config)
            with patch(
                "scripts.pipeline.format.cjk.base.base_code_digest",
                return_value="f" * 64,
            ):
                code_cache = BuildCache(cfg)
                self.assertFalse(CJKBaseResolver(cfg, cache=code_cache)._local(entry))
                self.assertFalse(output.base_state(code_cache).ready)

            # Re-record, then change producer tool version.
            with patch(
                "scripts.pipeline.format.cjk.base.tool_versions",
                return_value={"fonttools": "next", "skia-pathops": "1.0"},
            ):
                tool_cache = BuildCache(cfg)
                self.assertFalse(CJKBaseResolver(cfg, cache=tool_cache)._local(entry))
                self.assertFalse(output.base_state(tool_cache).ready)

    def test_managed_source_reuse_checks_digest_and_actual_origin(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            cfg = resolve("--cjk", "jp", "--cjk-variable", "--no-nf")
            (output,) = cjk_outputs(cfg)
            template = output.entry.build_config
            remote = root / "remote.ttf"
            remote.write_bytes(b"verified source")
            url, target = remote.as_uri(), root / "nominal.ttf"
            # No source at target, only the origin/digest managed blob.
            for pin in (None, hash_file(remote)):
                with self.subTest(pin=pin):
                    path = resolve_cached_download(
                        "source", target, url, expected_sha256=pin
                    )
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
                        output.entry,
                        build_config=config,
                        is_builtin=False,
                        preset_id=None,
                        preset_spec=None,
                    )
                    output.entry = custom
                    for base in variable_paths(config):
                        base.write_bytes(b"base")
                    cache = BuildCache(cfg)
                    self._record_local_vf(cache, config)
                    self.assertTrue(CJKBaseResolver(cfg, cache=cache)._local(custom))
                    self.assertTrue(output.base_state(cache).ready)

                    path.write_bytes(b"wrong source")
                    tampered_cache = BuildCache(cfg)
                    self.assertFalse(
                        CJKBaseResolver(cfg, cache=tampered_cache)._local(custom)
                    )
                    self.assertFalse(output.base_state(tampered_cache).ready)
                    resolve_cached_download("source", target, url, expected_sha256=pin)

                    # No cache: only a preset matching its published digest can bypass the build.
                    uncached_cfg = replace(
                        cfg, behavior=replace(cfg.behavior, cache=False)
                    )
                    uncached = CJKBaseResolver(
                        uncached_cfg, cache=BuildCache(uncached_cfg)
                    )
                    write_variable_hash(config)
                    self.assertFalse(uncached._local(custom))
                    self.assertTrue(
                        uncached._local(
                            replace(custom, is_builtin=True, preset_id="jp")
                        )
                    )

    def test_archive_record_cannot_satisfy_local_source_and_vice_versa(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            cfg = resolve("--cjk", "jp", "--cjk-variable", "--no-nf")
            (output,) = cjk_outputs(cfg)
            template = output.entry.build_config
            source = root / "source.ttf"
            source.write_bytes(b"src")
            feature = root / "feature.ttf"
            feature.write_bytes(b"feat")
            config = replace(
                template,
                source=replace(template.source, path=source, download=None),
                output=replace(template.output, dir=root),
                feature_font_path=feature,
            )
            custom = replace(
                output.entry,
                build_config=config,
                is_builtin=False,
                preset_id=None,
                preset_spec=None,
            )
            for base in variable_paths(config):
                base.write_bytes(b"base")
            write_variable_hash(config)
            archive_key = archive_base_key(config, "variable")
            assert archive_key is not None

            cache = BuildCache(cfg)
            vf_name = variable_base_cache_name(config)
            cache.persist_records(
                {vf_name: archive_key}, {vf_name: list(variable_paths(config))}
            )
            self.assertFalse(
                resolve_cjk_base_state(custom, "variable", (), cache).ready
            )
            self.assertFalse(CJKBaseResolver(cfg, cache=cache)._local(custom))

            # OutputPlanner reflects the same base distinction.
            planner_cfg = replace(cfg, cjk=replace(cfg.cjk, entries=[custom]))
            planner = OutputPlanner(planner_cfg, BuildCache(planner_cfg))
            self.assertFalse(planner.is_up_to_date(planner.get("jp-variable")))


if __name__ == "__main__":
    unittest.main()
