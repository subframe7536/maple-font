import json
import multiprocessing
import os
import time
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import cast
from unittest.mock import patch

from scripts.cjk.archive import write_static_hash
from scripts.pipeline import main as build_pipeline
from scripts.pipeline.cache import BuildCache, CompileCache, InstanceUfoCache
from scripts.pipeline.compiler import _compile_key
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.selection import OutputPlanner
from scripts.tests.helpers import resolve, scratch
from scripts.utils.files import atomic_output, is_fresh, newest_mtime


def touch(path: Path, ns: int, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, ns=(ns, ns))
    return path


def _stage_googlefonts(timestamp, _cfg, stale, layout) -> None:
    for output in stale:
        for path in output.files(layout[output.name]):
            touch(path, timestamp, b"googlefonts-official")


def _kill_after_copy(copy, src, dst, *args, **kwargs) -> None:
    copy(src, dst, *args, **kwargs)
    os._exit(137)


def _interrupt_googlefonts_publish(timestamp: int) -> None:
    with (
        patch.object(
            build_pipeline,
            "compile_and_postprocess",
            side_effect=partial(_stage_googlefonts, timestamp),
        ),
        patch.object(
            build_pipeline.shutil,
            "copy2",
            side_effect=partial(_kill_after_copy, build_pipeline.shutil.copy2),
        ),
    ):
        build_pipeline.run_build(resolve("--googlefonts"))


class FreshnessTest(unittest.TestCase):
    def test_output_must_be_newer_than_every_input(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            old, new = 1_000_000_000, 2_000_000_000
            source = touch(root / "src" / "a.txt", old)
            os.utime(root / "src", ns=(old, old))  # directories count as inputs too
            output = touch(root / "out.ttf", new)
            self.assertTrue(is_fresh([output], [root / "src"]))
            source_newer = new + 2_000_000_000
            touch(source, source_newer)
            # Creating the source also updates its parent directory to wall-clock
            # time; keep the directory older so this assertion isolates the file.
            os.utime(root / "src", ns=(new, new))
            self.assertFalse(is_fresh([output], [root / "src"]))
            self.assertEqual(newest_mtime([source]), source_newer)

    def test_missing_or_empty_outputs_are_never_fresh(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            empty = touch(root / "empty.ttf", 2_000_000_000, b"")
            self.assertFalse(is_fresh([root / "missing.ttf"], []))
            self.assertFalse(is_fresh([empty], []))
            self.assertFalse(is_fresh([], []))

    def test_missing_inputs_make_outputs_stale(self) -> None:
        with scratch() as tmp:
            output = touch(Path(tmp) / "out.ttf", 2_000_000_000)
            self.assertFalse(is_fresh([output], [Path(tmp) / "nope"]))


class CacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = scratch()
        self.addCleanup(self.tmp.cleanup)
        self.previous = Path.cwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.previous)
        self.cfg = resolve("--format", "ttf")
        sources = Path("sources")
        (sources / "features").mkdir(parents=True)
        (sources / "MapleMono-Regular.ufo").mkdir()
        (sources / "MapleMono-Italic.ufo").mkdir()
        (sources / "MapleMono.designspace").write_text("regular", encoding="utf-8")
        (sources / "MapleMono-Italic.designspace").write_text(
            "italic", encoding="utf-8"
        )
        # Newer than anything in scripts/, so only the key and the inputs matter.
        self.future = time.time_ns() + 3_600 * 10**9

    def _ttf_style_files(self, ttf: Ttf) -> dict[str, list[Path]]:
        directory = Path("fonts") / ttf.dirname()
        return {
            ttf.style_cache_name(style): [ttf.style_file(directory, style)]
            for style in ttf.configured_styles()
        }

    def _record_ttf(self, cache: BuildCache, ttf: Ttf) -> None:
        cache.replace_group(ttf.name, ttf.cache_records(), self._ttf_style_files(ttf))

    def _record_output(self, cache: BuildCache, outputs: OutputPlanner, output) -> None:
        if isinstance(output, Ttf) and output.name == "ttf":
            self._record_ttf(cache, output)
        else:
            cache.record(output.name, outputs.key(output), outputs.public_files(output))

    def test_valid_needs_matching_key_and_fresh_files(self) -> None:
        cache = BuildCache(self.cfg)
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        self.assertFalse(cache.is_valid("ttf", "k1", [font], []))
        cache.record("ttf", "k1", [font])
        cache.save()
        reloaded = BuildCache(self.cfg)
        self.assertTrue(reloaded.is_valid("ttf", "k1", [font], []))
        self.assertFalse(reloaded.is_valid("ttf", "k2", [font], []))

    def test_newer_input_makes_an_output_stale(self) -> None:
        cache = BuildCache(self.cfg)
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        source = touch(Path("sources/a.ufo"), self.future + 10**9)
        cache.record("ttf", "k", [font])
        self.assertFalse(cache.is_valid("ttf", "k", [font], [source]))

    def test_disabled_cache_never_hits(self) -> None:
        cache = BuildCache(resolve("--format", "ttf", "--no-cache"))
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        cache.record("ttf", "k", [font])
        self.assertFalse(cache.is_valid("ttf", "k", [font], []))

    def test_compile_output_round_trips(self) -> None:
        cache = CompileCache(self.cfg)
        raw = touch(Path("fonts/.cache/temp/gftools/ttf/a.ttf"), self.future, b"font")
        products = {"ttf": [raw]}
        self.assertFalse(cache.restore("key", products, []))
        cache.save("key", products)
        raw.unlink()
        self.assertTrue(cache.restore("key", products, []))
        self.assertEqual(raw.read_bytes(), b"font")
        self.assertFalse(cache.restore("other-key", products, []))

    def test_instance_ufo_cache_round_trips_with_ninja_log(self) -> None:
        cache = InstanceUfoCache(self.cfg)
        source_dir = Path("stage/instance_ufos")
        ufo_path = touch(source_dir / "regular3.ufo.json", self.future, b'{"ufo":1}')
        ninja_log = Path("stage/.ninja_log")
        ninja_log.write_text(
            "# ninja log v7\n"
            f"0\t100\t{ufo_path.stat().st_mtime_ns}\tinstance_ufos/regular3.ufo.json\tabc123\n",
            encoding="utf-8",
        )
        mapping = {"regular3": "MapleMono-Regular"}
        cache.save("inst-key", source_dir, mapping, ninja_log_path=ninja_log)

        restore_dir = Path("stage2/instance_ufos")
        restored_log = Path("stage2/.ninja_log")
        staged_ds_mtime = self.future + 10_000_000_000
        restored = cache.restore(
            "inst-key",
            restore_dir,
            mapping,
            [],
            min_mtime_ns=staged_ds_mtime,
            ninja_log_path=restored_log,
        )
        self.assertEqual(restored, {"regular3"})
        restored_ufo = restore_dir / "regular3.ufo.json"
        self.assertEqual(restored_ufo.read_bytes(), b'{"ufo":1}')
        self.assertGreater(restored_ufo.stat().st_mtime_ns, staged_ds_mtime)
        log_lines = restored_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(log_lines[0], "# ninja log v7")
        self.assertEqual(
            log_lines[1].split("\t"),
            [
                "0",
                "0",
                str(restored_ufo.stat().st_mtime_ns),
                "instance_ufos/regular3.ufo.json",
                "abc123",
            ],
        )

        # Cached file keeps its original mtime so newer source inputs still invalidate it.
        cached_ufo = Path(
            "fonts/.cache/instance-ufos/inst-key/MapleMono-Regular.ufo.json"
        )
        self.assertEqual(cached_ufo.stat().st_mtime_ns, self.future)
        newer_input = touch(Path("sources/newer.ufo"), self.future + 1_000_000)
        self.assertEqual(
            cache.restore(
                "inst-key",
                Path("stage3/instance_ufos"),
                mapping,
                [newer_input],
                min_mtime_ns=staged_ds_mtime,
                ninja_log_path=Path("stage3/.ninja_log"),
            ),
            set(),
        )
        # Mismatched instance selector key must not replay an unrelated command hash.
        self.assertEqual(
            cache.restore(
                "inst-key",
                Path("stage4/instance_ufos"),
                {"regular9": "MapleMono-Regular"},
                [],
                min_mtime_ns=staged_ds_mtime,
                ninja_log_path=Path("stage4/.ninja_log"),
            ),
            set(),
        )

    def test_compiler_change_misses_public_and_raw_outputs(self) -> None:
        public = OutputPlanner(self.cfg, BuildCache(self.cfg))
        ttf = cast("Ttf", public.get("ttf"))
        products = {"ttf": public.public_files(ttf)}
        for path in products["ttf"]:
            touch(path, self.future)
        self._record_ttf(public.cache, ttf)
        public.cache.save()
        raw = CompileCache(self.cfg)
        raw.save(_compile_key(self.cfg, "ttf"), products)
        self.assertTrue(
            OutputPlanner(self.cfg, BuildCache(self.cfg)).is_up_to_date(ttf)
        )
        self.assertTrue(raw.restore(_compile_key(self.cfg, "ttf"), products, []))
        with patch(
            "scripts.pipeline.output.tool_versions", return_value={"fontmake": "next"}
        ):
            self.assertFalse(
                OutputPlanner(self.cfg, BuildCache(self.cfg)).is_up_to_date(ttf)
            )
            self.assertFalse(raw.restore(_compile_key(self.cfg, "ttf"), products, []))

    def test_ttf_style_expansion_only_builds_new_styles(self) -> None:
        original = resolve("--format", "ttf", "--debug")
        original_cache = BuildCache(original)
        original_outputs = OutputPlanner(original, original_cache)
        original_ttf = cast("Ttf", original_outputs.get("ttf"))
        for style in original_ttf.configured_styles():
            touch(
                original_ttf.style_file(Path("fonts/TTF"), style),
                self.future,
            )
        self._record_ttf(original_cache, original_ttf)
        original_cache.save()

        expanded = resolve("--format", "ttf", "--debug", "--least-styles")
        expanded_outputs = OutputPlanner(expanded, BuildCache(expanded))
        self.assertEqual([out.name for out in expanded_outputs.stale()], ["ttf"])
        self.assertEqual(
            cast("Ttf", expanded_outputs.get("ttf")).styles_to_build,
            ["Bold", "BoldItalic"],
        )

    def test_ttf_style_reduction_reuses_remaining_styles(self) -> None:
        original = resolve("--format", "ttf", "--debug", "--least-styles")
        original_cache = BuildCache(original)
        original_outputs = OutputPlanner(original, original_cache)
        original_ttf = cast("Ttf", original_outputs.get("ttf"))
        for style in original_ttf.configured_styles():
            touch(original_ttf.style_file(Path("fonts/TTF"), style), self.future)
        self._record_ttf(original_cache, original_ttf)
        original_cache.save()

        reduced = resolve("--format", "ttf", "--debug")
        reduced_outputs = OutputPlanner(reduced, BuildCache(reduced))
        self.assertEqual(reduced_outputs.stale(), [])

    def test_compile_output_overwrite_replaces_previous_entry(self) -> None:
        cache = CompileCache(self.cfg)
        raw = touch(Path("fonts/.cache/temp/gftools/ttf/a.ttf"), self.future, b"v1")
        cache.save("key", {"ttf": [raw]})
        touch(raw, self.future + 1, b"v2")
        cache.save("key", {"ttf": [raw]})
        raw.unlink()
        self.assertTrue(cache.restore("key", {"ttf": [raw]}, []))
        self.assertEqual(raw.read_bytes(), b"v2")

    def test_stale_unrequested_upstream_does_not_invalidate_downstream(self) -> None:
        cfg_a = resolve("--format", "ttf", "--debug")
        cache_a = BuildCache(cfg_a)
        outputs_a = OutputPlanner(cfg_a, cache_a)
        ttf_a = cast("Ttf", outputs_a.get("ttf"))
        for path in outputs_a.public_files(ttf_a):
            touch(path, self.future)
        self._record_ttf(cache_a, ttf_a)
        cache_a.save()

        cfg_b = resolve("--format", "ttf-autohint", "--debug", "--line-height", "1.2")
        cache_b = BuildCache(cfg_b)
        outputs_b = OutputPlanner(cfg_b, cache_b)
        hinted_b = outputs_b.get("ttf-autohint")
        for path in outputs_b.public_files(hinted_b):
            touch(path, self.future + 10**9)
        self._record_output(cache_b, outputs_b, hinted_b)
        cache_b.save()

        reloaded = OutputPlanner(cfg_b, BuildCache(cfg_b))
        self.assertEqual(reloaded.stale(), [])

    def test_upstream_source_change_invalidates_downstream_when_upstream_missing(
        self,
    ) -> None:
        cfg = resolve("--format", "ttf-autohint", "--debug")
        cache = BuildCache(cfg)
        outputs = OutputPlanner(cfg, cache)
        hinted = outputs.get("ttf-autohint")
        for path in outputs.public_files(hinted):
            touch(path, self.future)
        self._record_output(cache, outputs, hinted)
        cache.save()

        self.assertEqual(OutputPlanner(cfg, BuildCache(cfg)).stale(), [])
        touch(Path("sources/MapleMono.designspace"), self.future + 10**9)
        self.assertEqual(
            [output.name for output in OutputPlanner(cfg, BuildCache(cfg)).stale()],
            ["ttf", "ttf-autohint"],
        )

    def test_failed_rebuild_invalidates_previous_cache_key(self) -> None:
        cfg_a = resolve("--format", "ttf", "--debug")
        cache_a = BuildCache(cfg_a)
        outputs_a = OutputPlanner(cfg_a, cache_a)
        ttf_a = cast("Ttf", outputs_a.get("ttf"))
        regular, italic = outputs_a.public_files(ttf_a)
        touch(regular, self.future, b"config-a-regular")
        touch(italic, self.future, b"config-a-italic")
        self._record_ttf(cache_a, ttf_a)
        cache_a.save()

        self.assertEqual(OutputPlanner(cfg_a, BuildCache(cfg_a)).stale(), [])

        cfg_b = resolve("--format", "ttf", "--debug", "--line-height", "1.2")

        def fail_after_partial_write(_cfg, _stale, layout) -> None:
            target = layout["ttf"] / regular.name
            touch(target, self.future + 10**9, b"config-b-regular")
            raise RuntimeError("simulated mid-build failure")

        with (
            patch.object(
                build_pipeline,
                "compile_and_postprocess",
                side_effect=fail_after_partial_write,
            ),
            self.assertRaises(RuntimeError),
        ):
            build_pipeline.run_build(cfg_b)

        self.assertEqual(
            [output.name for output in OutputPlanner(cfg_a, BuildCache(cfg_a)).stale()],
            ["ttf"],
        )

    def test_cjk_clean_cache_forces_rebuild_on_hot_cache(self) -> None:
        os.chdir(self.previous)
        try:
            cfg = resolve(
                "--cjk", "jp", "--format", "ttf", "--debug", "--no-nf", "--no-hinted"
            )
        finally:
            os.chdir(self.tmp.name)
        cjk_config = cfg.get_selected_cjk_entries()[0].build_config
        cjk_config.output.dir.mkdir(parents=True, exist_ok=True)
        cjk_config.feature_font_path.parent.mkdir(parents=True, exist_ok=True)
        cjk_config.feature_font_path.touch()
        static_dir = cjk_config.output.dir / cjk_config.output.static_dir
        static_dir.mkdir(parents=True, exist_ok=True)
        prefix = cjk_config.naming.static_file_prefix
        for style in ("Regular", "Italic"):
            touch(static_dir / f"{prefix}-{style}.ttf", self.future)
        write_static_hash(cjk_config, static_dir)
        cache = BuildCache(cfg)
        outputs = OutputPlanner(cfg, cache)
        for output in outputs.wanted():
            for path in outputs.public_files(output):
                touch(path, self.future)
            self._record_output(cache, outputs, output)
        cache.save()

        self.assertEqual(OutputPlanner(cfg, BuildCache(cfg)).stale(), [])

        cleaned_entries = [
            replace(
                entry,
                common_options=replace(entry.common_options, clean_cache=True),
            )
            for entry in cfg.cjk.entries
        ]
        cfg_clean = replace(
            cfg,
            cjk=replace(cfg.cjk, entries=cleaned_entries),
        )
        self.assertEqual(
            [
                output.name
                for output in OutputPlanner(cfg_clean, BuildCache(cfg_clean)).stale()
            ],
            ["jp-static"],
        )

    def _seed_normal_build(self) -> tuple[Path, Path, Path, Path, Path]:
        cfg = resolve("--format", "variable,ttf,otf")
        cache = BuildCache(cfg)
        outputs = OutputPlanner(cfg, cache)
        for output in outputs.wanted():
            for path in outputs.public_files(output):
                touch(path, self.future, b"normal-font")
            self._record_output(cache, outputs, output)
        cache.save()

        gftools_entry = touch(
            Path("fonts/.cache/gftools/normal/ttf/MapleMono-Regular.ttf"),
            self.future,
            b"normal-raw",
        )
        cjk_file = touch(Path("fonts/CN/MapleMono-CN-Regular.ttf"), self.future, b"cn")
        nf_file = touch(Path("fonts/NF/MapleMono-NF-Regular.ttf"), self.future, b"nf")
        zip_file = touch(
            Path("fonts/archive/unrelated.zip"), self.future, b"unrelated-zip"
        )
        return (
            Path("fonts/TTF/MapleMono-Regular.ttf"),
            gftools_entry,
            cjk_file,
            nf_file,
            zip_file,
        )

    def test_googlefonts_preserves_artifacts_and_prevents_false_cache_hit(
        self,
    ) -> None:
        normal_cfg = resolve("--format", "variable,ttf,otf")
        _reg, gftools_entry, cjk_file, nf_file, zip_file = self._seed_normal_build()
        self.assertEqual(OutputPlanner(normal_cfg, BuildCache(normal_cfg)).stale(), [])

        def fake_googlefonts(_cfg, stale, layout) -> None:
            for output in stale:
                for path in output.files(layout[output.name]):
                    touch(path, self.future + 10**9, b"googlefonts-official")

        with patch.object(
            build_pipeline, "compile_and_postprocess", side_effect=fake_googlefonts
        ):
            build_pipeline.run_build(resolve("--googlefonts"))

        self.assertEqual(gftools_entry.read_bytes(), b"normal-raw")
        self.assertEqual(cjk_file.read_bytes(), b"cn")
        self.assertEqual(nf_file.read_bytes(), b"nf")
        self.assertEqual(zip_file.read_bytes(), b"unrelated-zip")
        self.assertEqual(
            [
                output.name
                for output in OutputPlanner(normal_cfg, BuildCache(normal_cfg)).stale()
            ],
            ["variable", "ttf", "otf"],
        )

    def test_googlefonts_failure_preserves_unaffected_cache_and_artifacts(self) -> None:
        regular, gftools_entry, cjk_file, nf_file, zip_file = self._seed_normal_build()
        normal_cfg = resolve("--format", "variable,ttf,otf")

        def fail_mid_googlefonts(_cfg, _stale, layout) -> None:
            staged = layout["ttf"] / regular.name
            touch(staged, self.future + 10**9, b"googlefonts-partial")
            raise RuntimeError("simulated googlefonts failure")

        with (
            patch.object(
                build_pipeline,
                "compile_and_postprocess",
                side_effect=fail_mid_googlefonts,
            ),
            self.assertRaises(RuntimeError),
        ):
            build_pipeline.run_build(resolve("--googlefonts"))

        self.assertEqual(regular.read_bytes(), b"normal-font")
        self.assertEqual(gftools_entry.read_bytes(), b"normal-raw")
        self.assertEqual(cjk_file.read_bytes(), b"cn")
        self.assertEqual(nf_file.read_bytes(), b"nf")
        self.assertEqual(zip_file.read_bytes(), b"unrelated-zip")
        self.assertEqual(
            Path("fonts/TTF/MapleMono-Italic.ttf").read_bytes(), b"normal-font"
        )
        remaining_keys = BuildCache.load_state()[0]
        self.assertIn("ttf:Regular", remaining_keys)
        self.assertIn("ttf:Italic", remaining_keys)
        self.assertIn("variable", remaining_keys)
        self.assertIn("otf", remaining_keys)
        self.assertEqual(OutputPlanner(normal_cfg, BuildCache(normal_cfg)).stale(), [])

    def test_family_renamed_only_by_case_keeps_fonts(self) -> None:
        old_font = touch(Path("fonts/TTF/MAPLEMONO-Regular.ttf"), self.future, b"old")

        def fake_build(_cfg, stale, layout) -> None:
            for output in stale:
                for path in output.files(layout[output.name]):
                    with atomic_output(path) as temporary:
                        temporary.write_bytes(b"new")

        with patch.object(
            build_pipeline, "compile_and_postprocess", side_effect=fake_build
        ):
            files = build_pipeline.run_build(resolve("--format", "ttf"))["TTF"]

        names = [path.name for path in old_font.parent.iterdir()]
        self.assertCountEqual(names, [path.name for path in files])
        self.assertEqual({path.read_bytes() for path in files}, {b"new"})

    def test_failed_renamed_build_keeps_previous_fonts(self) -> None:
        old_font = touch(Path("fonts/TTF/OldMono-Regular.ttf"), self.future, b"old")

        with (
            patch.object(
                build_pipeline,
                "compile_and_postprocess",
                side_effect=RuntimeError("simulated compile failure"),
            ),
            self.assertRaises(RuntimeError),
        ):
            build_pipeline.run_build(resolve("--format", "ttf"))

        self.assertEqual(old_font.read_bytes(), b"old")

    def test_googlefonts_does_not_prune_other_family_fonts(self) -> None:
        other_font = touch(
            Path("fonts/Variable/CustomMono[wght].ttf"), self.future, b"custom"
        )

        def fake_googlefonts(_cfg, stale, layout) -> None:
            for output in stale:
                for path in output.files(layout[output.name]):
                    touch(path, self.future + 10**9, b"googlefonts-official")

        with patch.object(
            build_pipeline, "compile_and_postprocess", side_effect=fake_googlefonts
        ):
            build_pipeline.run_build(resolve("--googlefonts"))

        self.assertEqual(other_font.read_bytes(), b"custom")

    def test_googlefonts_hard_kill_during_publish_never_leaves_false_cache_hit(
        self,
    ) -> None:
        normal_cfg = resolve("--format", "variable,ttf,otf")
        self._seed_normal_build()
        self.assertEqual(OutputPlanner(normal_cfg, BuildCache(normal_cfg)).stale(), [])

        child = multiprocessing.get_context("spawn").Process(
            target=_interrupt_googlefonts_publish, args=(self.future + 10**9,)
        )
        child.start()
        child.join()
        self.assertEqual(child.exitcode, 137)
        self.assertEqual(
            [
                output.name
                for output in OutputPlanner(normal_cfg, BuildCache(normal_cfg)).stale()
            ],
            ["variable", "ttf", "otf"],
        )

    def test_googlefonts_preserves_other_family_cache_hit(self) -> None:
        Path("config.json").write_text(
            json.dumps({"family_name": "Other Mono"}), encoding="utf-8"
        )
        other_cfg = resolve("--format", "ttf", "--debug")
        other_cache = BuildCache(other_cfg)
        other_outputs = OutputPlanner(other_cfg, other_cache)
        other_ttf = cast("Ttf", other_outputs.get("ttf"))
        for path in other_outputs.public_files(other_ttf):
            touch(path, self.future, b"other-mono")
        self._record_ttf(other_cache, other_ttf)
        other_cache.save()
        self.assertEqual(OutputPlanner(other_cfg, BuildCache(other_cfg)).stale(), [])

        def fake_googlefonts(_cfg, stale, layout) -> None:
            for output in stale:
                for path in output.files(layout[output.name]):
                    touch(path, self.future + 10**9, b"googlefonts-official")

        with patch.object(
            build_pipeline, "compile_and_postprocess", side_effect=fake_googlefonts
        ):
            build_pipeline.run_build(resolve("--googlefonts"))

        self.assertEqual(OutputPlanner(other_cfg, BuildCache(other_cfg)).stale(), [])
        self.assertIn("ttf:Regular", BuildCache.load_state()[0])
        self.assertIn("ttf:Italic", BuildCache.load_state()[0])

    def test_googlefonts_refilling_missing_normal_file_invalidates_cache_record(
        self,
    ) -> None:
        regular, _gftools, _cjk, _nf, _zip = self._seed_normal_build()
        regular.unlink()

        def fake_googlefonts(_cfg, stale, layout) -> None:
            for output in stale:
                for path in output.files(layout[output.name]):
                    touch(path, self.future + 10**9, b"googlefonts-official")

        with patch.object(
            build_pipeline, "compile_and_postprocess", side_effect=fake_googlefonts
        ):
            build_pipeline.run_build(resolve("--googlefonts"))

        self.assertNotIn("ttf:Regular", BuildCache.load_state()[0])
        self.assertTrue(regular.is_file())
        self.assertEqual(regular.read_bytes(), b"googlefonts-official")

    def test_legacy_pathless_cache_record_misses_without_wiping_disk(self) -> None:
        font = touch(Path("fonts/TTF/a.ttf"), self.future, b"legacy-font")
        cache_file = Path("fonts/build-cache.json")
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps({"keys": {"ttf": "k1"}}), encoding="utf-8")

        reloaded = BuildCache(self.cfg)
        self.assertFalse(reloaded.is_valid("ttf", "k1", [font], []))
        self.assertEqual(font.read_bytes(), b"legacy-font")
        self.assertTrue(cache_file.is_file())

    def test_warm_ttf_planning_scans_each_source_input_once(self) -> None:
        full_cfg = resolve("--format", "ttf")
        cache = BuildCache(full_cfg)
        outputs = OutputPlanner(full_cfg, cache)
        ttf = cast("Ttf", outputs.get("ttf"))
        self.assertEqual(len(ttf.configured_styles()), 16)
        for path in outputs.public_files(ttf):
            touch(path, self.future, b"normal-font")
        self._record_ttf(cache, ttf)
        cache.save()

        seen_paths: list[Path] = []
        from scripts.pipeline import selection as selection_module

        real_newest_mtime = selection_module.newest_mtime

        def counting_newest_mtime(paths):
            path_list = list(paths)
            seen_paths.extend(path_list)
            return real_newest_mtime(path_list)

        with patch.object(
            selection_module, "newest_mtime", side_effect=counting_newest_mtime
        ):
            warm = OutputPlanner(full_cfg, BuildCache(full_cfg))
            self.assertEqual(warm.stale(), [])

        self.assertEqual(len(seen_paths), len(set(seen_paths)))
        self.assertGreater(len(seen_paths), 0)

        # Deleting one font invalidates only that style.
        missing = Path("fonts/TTF/MapleMono-Bold.ttf")
        missing.unlink()
        partial = OutputPlanner(full_cfg, BuildCache(full_cfg))
        self.assertEqual([out.name for out in partial.stale()], ["ttf"])
        self.assertEqual(cast("Ttf", partial.get("ttf")).styles_to_build, ["Bold"])

        # Modifying one source file invalidates all remaining warm styles.
        touch(missing, self.future, b"normal-font")
        touch(Path("sources/MapleMono.designspace"), self.future + 10**9)
        modified = OutputPlanner(full_cfg, BuildCache(full_cfg))
        self.assertEqual([out.name for out in modified.stale()], ["ttf"])
        self.assertEqual(len(cast("Ttf", modified.get("ttf")).styles_to_build), 16)


if __name__ == "__main__":
    unittest.main()
