from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from fontTools.designspaceLib import DesignSpaceDocument

from scripts.pipeline.compiler.ninja import (
    FontmakeOutput,
    _use_windows_module_launcher,
)
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import (
    create_process_executor,
    create_thread_executor,
    run_jobs,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor

    from scripts.pipeline.cache.instances import InstanceCache


@dataclass(frozen=True, slots=True)
class FontmakeBranchJob:
    designspace_path: Path
    output: FontmakeOutput
    target: Path
    interpolate: bool | str = False
    source_label: str = ""
    width_transform: tuple[int, int] | None = None
    production_names: bool = False
    otf_target: Path | None = None
    ninja_workers: int = 1
    instance_cache: InstanceCache | None = None

    @property
    def label(self) -> str:
        return "ttf+otf" if self.otf_target is not None else self.output


def select_same_drive_workspace(
    preferred_workspace: Path,
    source_paths: Sequence[Path],
) -> Path:
    """Keep temporary Designspace workspaces on the same Windows drive as inputs."""
    workspace = preferred_workspace.resolve()
    source_dirs = [path.resolve().parent for path in source_paths]
    if source_dirs and any(
        workspace.drive.casefold() != src_dir.drive.casefold()
        for src_dir in source_dirs
    ):
        target_drive = source_dirs[0].drive.casefold()
        system_temp = Path(tempfile.gettempdir()).resolve()
        workspace = (
            system_temp
            if system_temp.drive.casefold() == target_drive
            else source_dirs[0]
        )
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


def gftools_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key in ("TMPDIR", "TEMP", "TMP"):
        env[key] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(__file__).resolve().parents[3]), env.get("PYTHONPATH", "")]
    )
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONUTF8"] = "1"
    env["NINJA_STATUS"] = "[%f/%t] "
    return env


def compile_fontmake_branches(
    jobs: list[FontmakeBranchJob],
    use_processes: bool = False,
    executor: Executor | None = None,
) -> None:
    """Compile independent source branches in parallel."""
    if not jobs:
        return
    summary = ", ".join(f"{job.label}:{job.source_label or 'default'}" for job in jobs)
    logger.info("Compile %d gftools branch job(s): %s", len(jobs), summary)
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
        "--production-names" if job.production_names else "--no-production-names",
    ]
    if job.output == "variable":
        args.append("--keep-overlaps --check-compatibility")
    else:
        args.append("--overlaps-backend pathops")
    if job.output == "otf":
        args.append("--optimize-cff 2")
    args.append("--filter FlattenComponentsFilter")
    args.append("--filter DecomposeTransformedComponentsFilter")
    if job.width_transform:
        width, reference = job.width_transform
        args.append(
            f'--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


def _compile_fontmake_branch(job: FontmakeBranchJob) -> None:
    """Minimal fallback: run a per-branch gftools recipe when provider config is absent."""
    set_log_task(job.output)
    logger.debug("gftools fallback: %s (%s)", job.label, job.source_label)
    workspace = select_same_drive_workspace(
        job.target.parent,
        [job.designspace_path],
    )
    with tempfile.TemporaryDirectory(dir=workspace, prefix="gf-") as tmp:
        root = Path(tmp)
        source = "source.designspace"
        document = DesignSpaceDocument.fromfile(job.designspace_path)
        recipe: dict[str, list[dict[str, str]]] = {}
        outputs: dict[str, Path] = {}
        store = None
        missing: list[Path] = []
        if job.output == "variable":
            recipe["variable.ttf"] = [
                {"source": source},
                {"operation": "buildVariable", "args": _compiler_args(job)},
            ]
            outputs["variable.ttf"] = job.target
        else:
            interpolate_args = "--check-compatibility"
            if job.instance_cache:
                store = job.instance_cache.open(job.source_label, interpolate_args)
            static_jobs = [job]
            if job.otf_target is not None:
                static_jobs.append(
                    replace(job, output="otf", target=job.otf_target, otf_target=None)
                )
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
                ufo = Path(f"instance_ufos/instance{index}.ufo.json")
                cached = store is not None and store.restore(root / ufo)
                if store and not cached:
                    missing.append(root / ufo)
                stem = f"{instance.familyName}-{instance.styleName}".replace(" ", "")
                # gftools shares identical instantiateUfo steps within one graph.
                for branch in static_jobs:
                    target = f"instance{index}.{branch.output}"
                    steps = (
                        [{"source": ufo.as_posix()}]
                        if cached
                        else [
                            {"source": source},
                            {
                                "operation": "instantiateUfo",
                                "instance_name": instance.name,
                                "args": interpolate_args,
                            },
                        ]
                    )
                    recipe[target] = [
                        *steps,
                        {
                            "operation": "buildTTF"
                            if branch.output == "ttf"
                            else "buildOTF",
                            "args": _compiler_args(branch),
                        },
                    ]
                    outputs[target] = (
                        branch.target / Path(f"{stem}.{branch.output}").name
                    )
        if not recipe:
            raise ValueError(f"No matching instances in {job.designspace_path}")
        document.write(root / source)
        (root / "config.yaml").write_text(
            yaml.safe_dump({"sources": [source], "recipe": recipe}), encoding="utf-8"
        )
        env = gftools_env(root)
        label = job.source_label or "default"
        for command in (
            [sys.executable, "-m", "gftools.builder", "--no-ninja", "config.yaml"],
            [sys.executable, "-m", "ninja", f"-j{job.ninja_workers}"],
        ):
            if command[2] == "gftools.builder":
                logger.info(
                    "Generate gftools recipe (%s/%s, %d target(s))",
                    job.label,
                    label,
                    len(outputs),
                )
            else:
                logger.info(
                    "Run gftools Ninja build (%s/%s, %d target(s))",
                    job.label,
                    label,
                    len(outputs),
                )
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
                    f"gftools {job.label} failed: {result.stdout}{result.stderr}"
                )
        if store:
            store.save(missing)
        for name, path in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, path)
        logger.info(
            "Built gftools %s (%s, %d file(s))",
            job.label,
            label,
            len(outputs),
        )
