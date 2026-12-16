from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import yaml
from fontTools.designspaceLib import DesignSpaceDocument

from scripts.font_ops.designspace import (
    PreparedDesignspaceSource,
    SourceStyle,
    _apply_designspace_weight_mapping,
    _apply_metrics_and_width_to_sources,
    _extract_weight_axis_mapping,
    _resolve_default_source_vertical_metric,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import (
    create_process_executor,
    create_thread_executor,
    run_jobs,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor


FontmakeOutput = Literal["variable", "ttf", "otf"]


@dataclass(frozen=True, slots=True)
class FontmakeBranchJob:
    designspace_path: Path
    output: FontmakeOutput
    target: Path
    interpolate: bool | str = False
    source_label: str = ""
    width_transform: tuple[int, int] | None = None
    googlefonts: bool = False


def compile_fontmake_branches(
    jobs: list[FontmakeBranchJob],
    use_processes: bool = False,
    executor: Executor | None = None,
) -> None:
    """Compile one output format for all prepared sources in parallel."""
    if not jobs:
        return
    if executor is not None:
        run_jobs(executor, _compile_fontmake_branch, jobs)
        return
    if use_processes:
        with create_process_executor(
            len(jobs), fallback_to_threads=True
        ) as process_executor:
            run_jobs(process_executor, _compile_fontmake_branch, jobs)
        return
    with create_thread_executor(len(jobs)) as thread_executor:
        run_jobs(thread_executor, _compile_fontmake_branch, jobs)


def _compiler_args(job: FontmakeBranchJob) -> str:
    args = [
        "--feature-writer None",
        "--no-generate-GDEF",
        "--no-subset",
        "--production-names" if job.googlefonts else "--no-production-names",
    ]
    if job.output == "variable":
        args.append("--keep-overlaps --check-compatibility")
    else:
        args.append("--overlaps-backend pathops")
    if job.output == "otf":
        args.append("--optimize-cff 2")
    if job.googlefonts:
        args.append("--filter FlattenComponentsFilter")
    if job.googlefonts or job.output != "variable":
        args.append("--filter DecomposeTransformedComponentsFilter")
    if job.width_transform:
        width, reference = job.width_transform
        args.append(
            f'--filter "scripts.font_ops.glyph_transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


def _use_windows_module_launcher(graph: Path, executable: str) -> None:
    """Bypass uv console launchers in the Windows rules emitted by gftools."""
    # Ninja wraps long commands with a dollar sign and a newline between words.
    command = re.compile(r"\bcmd (?:\$\n +)?/c (?:\$\n +)?fontmake(?= )")
    python = subprocess.list2cmdline([executable]).replace("$", "$$")
    text = graph.read_text(encoding="utf-8")
    updated = command.sub(lambda _: f"{python} -m fontmake", text)
    if updated != text:
        graph.write_text(updated, encoding="utf-8", newline="\n")


def _compile_fontmake_branch(job: FontmakeBranchJob) -> None:
    """Run a gftools recipe in its own directory so Ninja and instance UFOs stay private."""
    set_log_task(job.output)
    logger.debug("gftools: %s (%s)", job.output, job.source_label)
    # Designspace writes relative UFO paths, which cannot cross Windows drives.
    source_dir = job.designspace_path.resolve().parent
    workspace = job.target.parent.resolve()
    if workspace.drive.casefold() != source_dir.drive.casefold():
        workspace = source_dir
    workspace.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=workspace, prefix="gf-") as tmp:
        root = Path(tmp)
        source = "source.designspace"
        document = DesignSpaceDocument.fromfile(job.designspace_path)
        recipe: dict[str, list[dict[str, str]]] = {}
        outputs: dict[str, Path] = {}
        args = _compiler_args(job)
        if job.output == "variable":
            recipe["variable.ttf"] = [
                {"source": source},
                {"operation": "buildVariable", "args": args},
            ]
            outputs["variable.ttf"] = job.target
        else:
            for index, instance in enumerate(document.instances):
                name = instance.name or f"{instance.familyName} {instance.styleName}"
                if isinstance(job.interpolate, str) and not re.fullmatch(
                    job.interpolate, name
                ):
                    continue
                if not instance.lib.get("com.schriftgestaltung.export", True):
                    continue
                # Recipe arguments enter Ninja shell commands. Use local identifiers only.
                instance.name = f"instance{index}"
                instance.path = str(root / "instance_ufos" / f"instance{index}.ufo")
                target = f"instance{index}.{job.output}"
                recipe[target] = [
                    {"source": source},
                    {
                        "operation": "instantiateUfo",
                        "instance_name": instance.name,
                        "args": "--check-compatibility",
                    },
                    {
                        "operation": "buildTTF" if job.output == "ttf" else "buildOTF",
                        "args": args,
                    },
                ]
                stem = f"{instance.familyName}-{instance.styleName}".replace(" ", "")
                outputs[target] = job.target / Path(f"{stem}.{job.output}").name
        if not recipe:
            raise ValueError(f"No matching instances in {job.designspace_path}")
        document.write(root / source)
        (root / "config.yaml").write_text(
            yaml.safe_dump({"sources": [source], "recipe": recipe}), encoding="utf-8"
        )
        env = os.environ.copy()
        for key in ("TMPDIR", "TEMP", "TMP"):
            env[key] = str(root)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[2]), env.get("PYTHONPATH", "")]
        )
        env["PATH"] = os.pathsep.join(
            [str(Path(sys.executable).parent), env.get("PATH", "")]
        )
        env["PYTHONUTF8"] = "1"
        for command in (
            [sys.executable, "-m", "gftools.builder", "--no-ninja", "config.yaml"],
            [sys.executable, "-m", "ninja", "-j1"],
        ):
            if os.name == "nt" and command[2] == "ninja":
                _use_windows_module_launcher(root / "build.ninja", sys.executable)
            result = subprocess.run(
                command,
                cwd=root,
                env=env,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode:
                raise RuntimeError(
                    f"gftools {job.output} failed: {result.stdout}{result.stderr}"
                )
        for name, path in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, path)


__all__ = [
    "FontmakeBranchJob",
    "FontmakeOutput",
    "PreparedDesignspaceSource",
    "SourceStyle",
    "_apply_designspace_weight_mapping",
    "_apply_metrics_and_width_to_sources",
    "_extract_weight_axis_mapping",
    "_resolve_default_source_vertical_metric",
    "compile_fontmake_branches",
    "materialize_prepared_source",
    "prepare_designspace_source",
]
