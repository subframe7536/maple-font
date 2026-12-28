"""Regression tests for unified CJK base caching."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.cjk.archive import (
    variable_paths,
    write_static_hash,
    write_variable_hash,
)
from scripts.cjk.assets import CJKBaseArchiveStore, static_base_dir
from scripts.cjk.builder.runner import CJKBuilder
from scripts.cjk.config.models import CJKTransformConfig, CJKUnicodeConfig
from scripts.pipeline.cache import BuildCache
from scripts.pipeline.format.cjk.base import (
    CJKBaseResolver,
    CJKDigestMemo,
    archive_base_key,
    local_variable_base_key,
    resolve_cjk_base_state,
    static_base_cache_name,
    static_base_cache_prefix,
    variable_base_cache_name,
)
from scripts.pipeline.format.cjk.output import CJKOutput
from scripts.pipeline.selection import OutputPlanner, cjk_outputs
from scripts.tests.cjk_fixture import write_tiny_cjk_vf
from scripts.tests.helpers import resolve, scratch
from scripts.utils.files import archive as make_zip_archive
from scripts.utils.hashing import hash_file


class CJKBaseCacheUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = scratch()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache_path = self.root / "build-cache.json"
        patcher = patch("scripts.pipeline.cache.CACHE_FILE", self.cache_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _custom_entry(self, locale: str = "My", *, out_dir: Path | None = None):
        cfg = resolve("--cjk", "jp", "--cjk-both", "--format", "variable")
        output = cjk_outputs(cfg)[0]
        source = self.root / f"{locale}-src.ttf"
        feature = self.root / f"{locale}-feat.ttf"
        source.write_bytes(f"src-{locale}".encode())
        feature.write_bytes(f"feat-{locale}".encode())
        target_dir = out_dir or (self.root / locale.lower())
        config = replace(
            output.entry.build_config,
            locale_name=locale,
            source=replace(
                output.entry.build_config.source, path=source, download=None
            ),
            output=replace(
                output.entry.build_config.output,
                dir=target_dir,
                regular_variable=f"MapleMono-{locale}-VF.ttf",
                italic_variable=f"MapleMono-{locale}-Italic-VF.ttf",
            ),
            feature_font_path=feature,
        )
        return replace(
            output.entry,
            entry_id=f"custom:{locale.lower()}",
            locale_name=locale,
            build_config=config,
            is_builtin=False,
            preset_id=None,
            preset_spec=None,
        )

    def test_single_pass_identity_computation_across_planner_and_resolver(
        self,
    ) -> None:
        entry = self._custom_entry("One")
        cfg = resolve(
            "--nf", "--nf-variable", "--cjk", "jp", "--cjk-both", "--cjk-variable"
        )
        cfg = replace(cfg, cjk=replace(cfg.cjk, entries=[entry]))
        cache = BuildCache(cfg)
        planner = OutputPlanner(cfg, cache)
        real_hash_file = hash_file
        counts: dict[Path, int] = {}

        def counting_hash(path: Path) -> str:
            counts[path] = counts.get(path, 0) + 1
            return real_hash_file(path)

        with (
            patch(
                "scripts.pipeline.format.cjk.base.hash_file", side_effect=counting_hash
            ),
            patch(
                "scripts.pipeline.format.cjk.base.base_code_digest",
                return_value="a" * 64,
            ) as code,
        ):
            for out in planner.wanted():
                planner.key(out)
            resolver = CJKBaseResolver(cfg, cache=cache, memo=planner._cjk_memo)
            resolver._local(entry)
            resolve_cjk_base_state(entry, "variable", (), cache, planner._cjk_memo)
            resolve_cjk_base_state(
                entry, "static", ("Regular", "Italic"), cache, planner._cjk_memo
            )

        self.assertEqual(counts[entry.build_config.source.path], 1)
        self.assertEqual(counts[entry.build_config.feature_font_path], 1)
        self.assertEqual(code.call_count, 1)

    def test_all_base_shaping_options_change_identity(self) -> None:
        entry = self._custom_entry("Opt")
        cfg = entry.build_config
        memo = CJKDigestMemo()
        base = local_variable_base_key(cfg, memo=memo)
        assert base is not None

        variants = [
            replace(
                cfg,
                source=replace(
                    cfg.source,
                    masters={
                        100: {"wght": 150.0},
                        400: {"wght": 400.0},
                        800: {"wght": 850.0},
                    },
                ),
            ),
            replace(cfg, source=replace(cfg.source, drop_tables=("STAT",))),
            replace(cfg, unicode=CJKUnicodeConfig(ranges=((0x4E01, 0x4E01),))),
            replace(cfg, unicode=replace(cfg.unicode, filter_encoding=None)),
            replace(
                cfg, unicode=replace(cfg.unicode, exclude_feature_codepoints=False)
            ),
            replace(cfg, transform=CJKTransformConfig(target_advance_width=1000)),
            replace(cfg, transform=replace(cfg.transform, x_scale=0.9)),
            replace(cfg, transform=replace(cfg.transform, y_shift=10)),
            replace(cfg, transform=replace(cfg.transform, italic_angle=12)),
            replace(cfg, naming=replace(cfg.naming, family_name="Other Family")),
            replace(cfg, hhea_metrics={**cfg.hhea_metrics, "ascent": 950}),
            replace(cfg, os2_metrics={**cfg.os2_metrics, "usWinAscent": 1050}),
            replace(cfg, post_metrics={**cfg.post_metrics, "underlinePosition": -100}),
        ]
        for variant in variants:
            with self.subTest(variant=variant.locale_name):
                self.assertNotEqual(local_variable_base_key(variant, memo=memo), base)

    def test_interrupted_vf_swap_invalidates_old_record_and_never_hits_partial(
        self,
    ) -> None:
        entry = self._custom_entry("Int")
        config = entry.build_config
        cfg = resolve("--cjk", "jp", "--format", "variable", "--no-nf")
        cache = BuildCache(cfg)
        vf_name = variable_base_cache_name(config)
        static_name = static_base_cache_name(config, "Regular")
        for path in variable_paths(config):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"old-vf")
        old_key = local_variable_base_key(config, memo=CJKDigestMemo(), refresh=True)
        assert old_key is not None
        cache.persist_records(
            {
                vf_name: old_key,
                static_name: "static:old",
                "ttf": "latin-key",
                "cjk-base-vf:other": "local:other",
            },
            {
                vf_name: list(variable_paths(config)),
                static_name: [static_base_dir(config) / "MapleMonoInt-Regular.ttf"],
                "ttf": [Path("fonts/TTF/MapleMono-Regular.ttf")],
                "cjk-base-vf:other": [Path("sources/cjk/other/MapleMono-Other-VF.ttf")],
            },
        )

        # Simulate interruption right after the first VF is replaced during rebuild.
        def interrupting_build(build_cfg, *_args, **_kwargs) -> Path:
            keys_during, _ = BuildCache.load_state()
            self.assertNotIn(vf_name, keys_during)
            self.assertNotIn(static_name, keys_during)
            self.assertEqual(keys_during.get("ttf"), "latin-key")
            self.assertEqual(keys_during.get("cjk-base-vf:other"), "local:other")
            regular, _italic = variable_paths(build_cfg)
            regular.write_bytes(b"half-new")
            raise RuntimeError("simulated crash during VF swap")

        resolver = CJKBaseResolver(cfg, cache=cache)
        with (
            patch(
                "scripts.pipeline.format.cjk.base.build_cjk_fonts",
                side_effect=interrupting_build,
            ),
            self.assertRaises(RuntimeError),
        ):
            resolver._build_variable(entry)

        keys_after, _ = BuildCache.load_state()
        self.assertNotIn(vf_name, keys_after)
        self.assertNotIn(static_name, keys_after)
        self.assertEqual(keys_after.get("ttf"), "latin-key")
        self.assertEqual(keys_after.get("cjk-base-vf:other"), "local:other")
        self.assertFalse(CJKBaseResolver(cfg, cache=BuildCache(cfg))._local(entry))

    def test_builtin_archive_reuse_without_original_source(self) -> None:
        cfg = resolve("--cjk", "cn", "--cjk-variable", "--no-nf")
        (output,) = cjk_outputs(cfg)
        out_dir = self.root / "cn"
        out_dir.mkdir(parents=True)
        missing_source = self.root / "does-not-exist.ttf"
        config = replace(
            output.entry.build_config,
            output=replace(output.entry.build_config.output, dir=out_dir),
            source=replace(
                output.entry.build_config.source, path=missing_source, download=None
            ),
        )
        entry = replace(
            output.entry, build_config=config, is_builtin=True, preset_id="cn"
        )
        # Seed a stale local: record to verify archive installation clears it
        # without persisting a redundant archive: record.
        cache = BuildCache(cfg)
        vf_name = variable_base_cache_name(config)
        cache.persist_records(
            {vf_name: "local:stale"}, {vf_name: list(variable_paths(config))}
        )

        # Create valid variable archive matching a local variable-cn.sha256.
        staging = self.root / "staging"
        staging.mkdir()
        for name in (config.output.regular_variable, config.output.italic_variable):
            write_tiny_cjk_vf(staging / name, light_x=100, regular_x=160, bold_x=260)
        archive_path = out_dir / config.output.variable_archive_name
        make_zip_archive(staging, archive_path, lambda p: p.endswith(".ttf"))
        tmp_cfg = replace(config, output=replace(config.output, dir=staging))
        write_variable_hash(tmp_cfg)
        (out_dir / config.output.variable_hash).write_bytes(
            (staging / config.output.variable_hash).read_bytes()
        )
        expected_key = archive_base_key(config, "variable")
        assert expected_key is not None

        store = CJKBaseArchiveStore(
            "https://github.com",
            on_before_replace_variable=lambda cfg: cache.invalidate_records(
                [variable_base_cache_name(cfg)],
                prefixes=(static_base_cache_prefix(cfg),),
            ),
        )
        self.assertTrue(store.ensure_variable_base(entry, remote=False))
        self.assertFalse(missing_source.exists())
        self.assertNotIn(vf_name, cache.keys)
        state = resolve_cjk_base_state(entry, "variable", (), cache)
        self.assertTrue(state.ready)
        self.assertEqual(state.kind, "archive-variable")
        self.assertEqual(state.identity, expected_key)

    def test_source_swap_during_build_does_not_record_stale_output_under_new_key(
        self,
    ) -> None:
        entry = self._custom_entry("Race")
        config = entry.build_config
        source = config.source.path
        source.write_bytes(b"source-A")
        cfg = resolve("--cjk", "jp", "--cjk-variable", "--no-nf")
        cache = BuildCache(cfg)
        vf_name = variable_base_cache_name(config)

        calls = 0

        def build_and_swap(build_cfg, *_args, **_kwargs) -> Path:
            nonlocal calls
            calls += 1
            for path in variable_paths(build_cfg):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"vf-from-A" if calls == 1 else b"vf-from-B")
            if calls == 1:
                # Simulate source replaced with B while generator read A.
                source.write_bytes(b"source-B")
            return build_cfg.source.path

        resolver = CJKBaseResolver(cfg, cache=cache)
        with patch(
            "scripts.pipeline.format.cjk.base.build_cjk_fonts",
            side_effect=build_and_swap,
        ):
            resolver.resolve_variable_base(entry)
            keys_after_race, _ = BuildCache.load_state()
            self.assertNotIn(vf_name, keys_after_race)

            # Next build must miss and rebuild cleanly from B, then record key(B).
            resolver.resolve_variable_base(entry)
            self.assertEqual(calls, 2)
            expected_b = local_variable_base_key(config, memo=CJKDigestMemo())
            keys_after_rebuild, _ = BuildCache.load_state()
            self.assertEqual(keys_after_rebuild.get(vf_name), expected_b)

            # Subsequent build hits cleanly.
            resolver.resolve_variable_base(entry)
            self.assertEqual(calls, 2)

    def test_feature_font_swap_during_static_instantiation_skips_cache_record(
        self,
    ) -> None:
        entry = self._custom_entry("FeatRace")
        config = entry.build_config
        cfg = resolve("--cjk", "jp", "--format", "ttf", "--debug", "--no-nf")
        cache = BuildCache(cfg)
        for path in variable_paths(config):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"vf")
        vf_key = local_variable_base_key(config, memo=CJKDigestMemo(), refresh=True)
        assert vf_key is not None
        vf_name = variable_base_cache_name(config)
        cache.persist_records(
            {vf_name: vf_key}, {vf_name: list(variable_paths(config))}
        )

        def instantiate_and_swap(build_cfg, *_args, required_styles=None, **_kwargs):
            static_dir = static_base_dir(build_cfg)
            static_dir.mkdir(parents=True, exist_ok=True)
            prefix = build_cfg.naming.static_file_prefix
            for style in required_styles or ():
                (static_dir / f"{prefix}-{style}.ttf").write_bytes(b"static-from-F1")
            build_cfg.feature_font_path.write_bytes(b"feature-F2")
            return static_dir

        resolver = CJKBaseResolver(cfg, cache=cache)
        with patch(
            "scripts.pipeline.format.cjk.base.instantiate_cjk_static_from_variable",
            side_effect=instantiate_and_swap,
        ):
            resolver.resolve_static_base(entry, ["Regular"])

        keys_after, _ = BuildCache.load_state()
        self.assertNotIn(static_base_cache_name(config, "Regular"), keys_after)
        self.assertNotEqual(
            keys_after.get(vf_name),
            local_variable_base_key(config, memo=CJKDigestMemo()),
        )

    def test_builder_stages_inputs_against_mid_build_swap(self) -> None:
        entry = self._custom_entry("Stage")
        config = replace(entry.build_config, temp_dir=self.root / "temp")
        cfg = resolve("--cjk", "jp", "--cjk-variable", "--no-nf")
        builder = CJKBuilder(config, cfg)
        staged_source = builder._stage_inputs(config.source.path)
        original_source = config.source.path.read_bytes()
        original_feature = config.feature_font_path.read_bytes()
        config.source.path.write_bytes(b"swapped-source")
        config.feature_font_path.write_bytes(b"swapped-feature")
        self.assertEqual(staged_source.read_bytes(), original_source)
        self.assertEqual(builder._feature_font_path.read_bytes(), original_feature)

    def test_builtin_static_archive_coexisting_with_local_vf_hits_on_second_build(
        self,
    ) -> None:
        cfg = resolve("--cjk", "cn", "--format", "ttf", "--debug", "--no-nf")
        (output,) = cjk_outputs(cfg)
        out_dir = self.root / "cn-static-coexist"
        out_dir.mkdir(parents=True)
        source = self.root / "coexist-src.ttf"
        feature = self.root / "coexist-feat.ttf"
        source.write_bytes(b"src-bytes")
        feature.write_bytes(b"feat-bytes")
        config = replace(
            output.entry.build_config,
            output=replace(output.entry.build_config.output, dir=out_dir),
            source=replace(
                output.entry.build_config.source, path=source, download=None
            ),
            feature_font_path=feature,
        )
        entry = replace(
            output.entry, build_config=config, is_builtin=True, preset_id="cn"
        )
        # Seed a valid local VF pair (no static styles instantiated from it).
        for path in variable_paths(config):
            path.write_bytes(b"local-vf")
        cache = BuildCache(cfg)
        local_key = local_variable_base_key(config, memo=CJKDigestMemo(), refresh=True)
        assert local_key is not None
        vf_name = variable_base_cache_name(config)
        cache.persist_records(
            {vf_name: local_key}, {vf_name: list(variable_paths(config))}
        )

        # Create a valid published static archive for Regular & Italic.
        staging = self.root / "static-staging"
        staging.mkdir()
        prefix = config.naming.static_file_prefix
        for style in ("Regular", "Italic"):
            (staging / f"{prefix}-{style}.ttf").write_bytes(f"static-{style}".encode())
        archive_path = out_dir / config.output.archive_name
        make_zip_archive(staging, archive_path, lambda p: p.endswith(".ttf"))
        write_static_hash(config, staging)

        planner_cfg = replace(cfg, cjk=replace(cfg.cjk, entries=[entry]))
        resolver = CJKBaseResolver(planner_cfg, cache=cache)
        install_calls = 0
        real_install = resolver.archive_store._install_static_archive

        def counting_install(*args, **kwargs):
            nonlocal install_calls
            install_calls += 1
            return real_install(*args, **kwargs)

        with patch.object(
            resolver.archive_store,
            "_install_static_archive",
            side_effect=counting_install,
        ):
            # Run 1 installs the published static archive.
            res1 = resolver.resolve_static_base(entry, ["Regular", "Italic"])
            self.assertEqual(res1.source_kind, "local-static")
            self.assertEqual(install_calls, 1)

            # After Run 1 saves the resolved state, Run 2 reports archive-static ready=True.
            state = resolve_cjk_base_state(
                entry, "static", ("Regular", "Italic"), cache
            )
            self.assertTrue(state.ready)
            self.assertEqual(state.kind, "archive-static")
            self.assertEqual(state.identity, archive_base_key(config, "static"))

            # Run 2 hits cache and does NOT reinstall.
            res2 = resolver.resolve_static_base(entry, ["Regular", "Italic"])
            self.assertEqual(res2.source_kind, "local-static")
            self.assertEqual(install_calls, 1)

            # Verify OutputPlanner also agrees with the resolver on Run 2.
            planner = OutputPlanner(planner_cfg, cache)
            cjk_out = planner.get("cn-static")
            assert isinstance(cjk_out, CJKOutput)
            self.assertTrue(cjk_out.base_state(cache).ready)
            self.assertEqual(
                cjk_out.base_state(cache).identity,
                archive_base_key(config, "static"),
            )


if __name__ == "__main__":
    unittest.main()
