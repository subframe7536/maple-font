from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

from scripts.cjk import instances as cjk_instances
from scripts.cjk.builder import static as cjk_static_builder
from scripts.cjk.instances import StaticInstanceJob
from scripts.tests.helpers import scratch

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.font_ops.names import FontNameConfig


class CjkStaticBatchTest(unittest.TestCase):
    def test_run_native_static_batch_reuses_single_input_and_skips_double_overlap(
        self,
    ) -> None:
        with scratch() as tmp:
            vf_path = Path(tmp) / "MapleMono-CN-VF.ttf"
            vf_path.write_bytes(b"vf-bytes")
            jobs = [
                StaticInstanceJob(
                    input_path=str(vf_path),
                    output_path=str(Path(tmp) / "Regular.ttf"),
                    coordinate=400.0,
                    name="Regular",
                    is_italic=False,
                    config=cast("CJKBuildConfig", object()),
                    font_config=cast("FontNameConfig", object()),
                ),
                StaticInstanceJob(
                    input_path=str(vf_path),
                    output_path=str(Path(tmp) / "Bold.ttf"),
                    coordinate=700.0,
                    name="Bold",
                    is_italic=False,
                    config=cast("CJKBuildConfig", object()),
                    font_config=cast("FontNameConfig", object()),
                ),
            ]
            seen_specs: list[dict[str, object]] = []
            finalized_flags: list[bool] = []

            def fake_batch(data: bytes, specs_json: str) -> list[bytes]:
                self.assertEqual(data, b"vf-bytes")
                seen_specs.extend(json.loads(specs_json))
                return [b"out-regular", b"out-bold"]

            class FakeFont:
                def close(self) -> None:
                    pass

            def fake_finalize(
                _font: object,
                _out: str,
                _name: str,
                _italic: bool,
                _cfg: object,
                _font_cfg: object,
                *,
                remove_overlaps: bool,
            ) -> None:
                finalized_flags.append(remove_overlaps)

            fake_native = SimpleNamespace(instantiate_variable_font_batch=fake_batch)
            with (
                patch.object(
                    cjk_static_builder, "load_native_module", return_value=fake_native
                ),
                patch.object(cjk_static_builder, "TTFont", return_value=FakeFont()),
                patch.object(
                    cjk_static_builder,
                    "finalize_static_font_instance",
                    side_effect=fake_finalize,
                ),
            ):
                ok = cjk_static_builder._run_native_static_batch(
                    vf_path, jobs, has_cff2=False, has_glyf=True
                )

            self.assertTrue(ok)
            self.assertEqual(len(seen_specs), 2)
            self.assertEqual(
                [s["axes"] for s in seen_specs], [{"wght": 400.0}, {"wght": 700.0}]
            )
            self.assertTrue(all(s["remove_overlaps"] is True for s in seen_specs))
            self.assertEqual(finalized_flags, [False, False])

    def test_run_native_static_batch_returns_false_without_native(self) -> None:
        with scratch() as tmp:
            vf_path = Path(tmp) / "MapleMono-CN-VF.ttf"
            vf_path.write_bytes(b"vf-bytes")
            job = StaticInstanceJob(
                input_path=str(vf_path),
                output_path=str(Path(tmp) / "Regular.ttf"),
                coordinate=400.0,
                name="Regular",
                is_italic=False,
                config=cast("CJKBuildConfig", object()),
                font_config=cast("FontNameConfig", object()),
            )
            with patch.object(
                cjk_static_builder, "load_native_module", return_value=None
            ):
                self.assertFalse(
                    cjk_static_builder._run_native_static_batch(
                        vf_path, [job], has_cff2=False, has_glyf=True
                    )
                )

    def test_run_native_static_batch_prefers_batch_to_files(self) -> None:
        with scratch() as tmp:
            vf_path = Path(tmp) / "MapleMono-CN-VF.ttf"
            vf_path.write_bytes(b"vf-bytes")
            out1 = str(Path(tmp) / "Regular.ttf")
            out2 = str(Path(tmp) / "Bold.ttf")
            jobs = [
                StaticInstanceJob(
                    input_path=str(vf_path),
                    output_path=out1,
                    coordinate=400.0,
                    name="Regular",
                    is_italic=False,
                    config=cast("CJKBuildConfig", object()),
                    font_config=cast("FontNameConfig", object()),
                ),
                StaticInstanceJob(
                    input_path=str(vf_path),
                    output_path=out2,
                    coordinate=700.0,
                    name="Bold",
                    is_italic=False,
                    config=cast("CJKBuildConfig", object()),
                    font_config=cast("FontNameConfig", object()),
                ),
            ]
            seen_call: list[tuple[str, list[dict[str, object]], list[str]]] = []
            submitted: list[tuple[str, bool]] = []

            def fake_batch_to_files(
                input_path: str, specs_json: str, output_paths: list[str]
            ) -> None:
                seen_call.append((input_path, json.loads(specs_json), output_paths))

            class FakeFuture:
                def result(self) -> None:
                    return None

            class FakeExecutor:
                def submit(self, fn: object, job: StaticInstanceJob, **kwargs: object):
                    assert fn is cjk_static_builder.finalize_static_font_file_job
                    submitted.append((job.output_path, bool(kwargs["remove_overlaps"])))
                    return FakeFuture()

            fake_native = SimpleNamespace(
                instantiate_variable_font_batch_to_files=fake_batch_to_files
            )
            with (
                patch.object(
                    cjk_static_builder, "load_native_module", return_value=fake_native
                ),
                patch.object(cjk_static_builder, "wait"),
            ):
                ok = cjk_static_builder._run_native_static_batch(
                    vf_path,
                    jobs,
                    has_cff2=False,
                    has_glyf=True,
                    executor=cast("Executor", FakeExecutor()),
                )

            self.assertTrue(ok)
            self.assertEqual(len(seen_call), 1)
            self.assertEqual(seen_call[0][0], str(vf_path))
            self.assertEqual(seen_call[0][2], [out1, out2])
            self.assertEqual(submitted, [(out1, False), (out2, False)])

    def test_instantiate_masters_from_vf_uses_native_batch_to_files(self) -> None:
        with scratch() as tmp:
            vf_path = Path(tmp) / "source.ttf"
            vf_path.write_bytes(b"vf")
            out_dir = Path(tmp) / "masters"
            masters = {
                100: {"wght": 250.0},
                400: {"wght": 450.0},
                800: {"wght": 900.0},
            }
            seen: list[tuple[str, list[dict[str, object]], list[str]]] = []

            def fake_batch_to_files(
                input_path: str, specs_json: str, output_paths: list[str]
            ) -> None:
                seen.append((input_path, json.loads(specs_json), output_paths))

            class UnusedExecutor:
                def submit(self, *_args: object, **_kwargs: object) -> None:
                    raise AssertionError("process pool should not be used")

            fake_native = SimpleNamespace(
                instantiate_variable_font_batch_to_files=fake_batch_to_files
            )
            with (
                patch.object(
                    cjk_instances, "load_native_module", return_value=fake_native
                ),
                patch.object(
                    cjk_instances,
                    "_probe_source_font_path_for_native",
                    return_value=(False, []),
                ),
            ):
                paths = cjk_instances.instantiate_masters_from_vf(
                    vf_path,
                    out_dir,
                    masters,
                    cast("Executor", UnusedExecutor()),
                    target_upem=1000,
                )

            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0][0], str(vf_path))
            self.assertEqual(
                [s["axes"] for s in seen[0][1]],
                [{"wght": 250.0}, {"wght": 450.0}, {"wght": 900.0}],
            )
            self.assertEqual(seen[0][2], [str(p) for p in paths])

    def test_instantiate_masters_from_vf_skips_native_batch_when_cff2_unconverted(
        self,
    ) -> None:
        with scratch() as tmp:
            vf_path = Path(tmp) / "source.otf"
            vf_path.write_bytes(b"vf")
            masters = {
                100: {"wght": 300.0},
                400: {"wght": 500.0},
                800: {"wght": 900.0},
            }
            self.assertFalse(
                cjk_instances._try_native_instantiate_masters_batch(
                    vf_path,
                    [
                        (100, masters[100]),
                        (400, masters[400]),
                        (800, masters[800]),
                    ],
                    [
                        Path(tmp) / "100.otf",
                        Path(tmp) / "400.otf",
                        Path(tmp) / "800.otf",
                    ],
                    drop_table_tags=(),
                    target_upem=1000,
                    transform_config=None,
                    convert_cff_to_glyf=False,
                )
            )


if __name__ == "__main__":
    unittest.main()
