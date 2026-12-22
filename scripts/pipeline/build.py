#!/usr/bin/env python3
"""The whole build: decide what is wanted, skip what is up to date, build the rest.

    want  = what the config asks for
    todo  = want, minus what is up to date, plus what those still need

Each name in ``want`` and ``todo`` is an output type. Its module says where it
lives, what it is made from and when it must be rebuilt (see ``outputs.py``).
"""

from __future__ import annotations

import json
import shutil
import time
from os import environ
from typing import TYPE_CHECKING, Any

from scripts.config.resolver import BuildConfigResolver
from scripts.pipeline import cjk, otf, ttf, ttf_autohint, variable, woff2
from scripts.pipeline.archive import archive_outputs
from scripts.pipeline.cache import Cache
from scripts.pipeline.compile import compile_base
from scripts.pipeline.nerd_font import static as nf
from scripts.pipeline.nerd_font import variable as nf_variable
from scripts.pipeline.outputs import INTERNAL, OUT, TEMP, prune, require_files
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.utils.errors import BuildDependencyError
from scripts.utils.files import write_json
from scripts.utils.hashing import hash_json
from scripts.utils.logging import (
    ENVIRONMENT_VARIABLE,
    TaskName,
    configure_logging,
    log_task,
    log_task_complete,
    logger,
)
from scripts.utils.process import (
    SynchronousExecutor,
    create_process_executor,
    is_ci,
    run_jobs,
)
from scripts.utils.version import version_tag

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout, Output

# gftools builds these together, and the modules below only post-process them.
BASE = ("variable", "ttf", "otf")

FONT_OUTPUTS: dict[str, Output] = {
    module.name: module
    for module in (variable, ttf, ttf_autohint, otf, woff2, nf, nf_variable)
}

# Outputs that are built by calling a function with (cfg, layout, executor).
BUILDERS: dict[str, Callable[[ResolvedConfig, Layout, Executor], None]] = {
    ttf_autohint.name: ttf_autohint.build,
    woff2.name: woff2.build,
    nf.name: nf.build,
    nf_variable.name: nf_variable.build,
}


def wanted_outputs(cfg: ResolvedConfig) -> list[str]:
    """Outputs the config asks for, upstream ones first."""
    names = [
        name
        for name, enabled in (
            ("variable", cfg.wants_format("variable")),
            ("ttf", cfg.wants_format("ttf")),
            ("ttf-autohint", cfg.wants_format("ttf-autohint")),
            ("otf", cfg.wants_format("otf") and not cfg.debug),
            ("woff2", cfg.wants_format("woff2") and not cfg.debug),
        )
        if enabled
    ]
    if cfg.nerd_font.enable:
        names.append("nf-variable" if cfg.nerd_font.variable else "nf")
    return [*names, *(out.name for out in cjk.outputs(cfg))]


def build(cfg: ResolvedConfig) -> None:
    started = log_build_start(cfg)
    if not cfg.cache:
        logger.info("Cache disabled: rebuild requested")
        shutil.rmtree(OUT, ignore_errors=True)
    cache = Cache(cfg)

    cjk_outputs = cjk.outputs(cfg)
    outputs: dict[str, Output] = {**FONT_OUTPUTS, **{o.name: o for o in cjk_outputs}}
    want = wanted_outputs(cfg)

    def public_files(name: str) -> list[Path]:
        out = outputs[name]
        return out.files(cfg, OUT / out.dirname(cfg))

    keys: dict[str, Any] = {}

    def key(name: str) -> Any:
        """Own config plus the keys of everything it is made from."""
        if name not in keys:
            out = outputs[name]
            keys[name] = {
                "own": out.key(cfg),
                "deps": {dep: key(dep) for dep in out.deps(cfg)},
            }
        return keys[name]

    up_to_date: dict[str, bool] = {}

    def is_up_to_date(name: str) -> bool:
        if name not in up_to_date:
            out = outputs[name]
            deps = out.deps(cfg)
            inputs = [*out.inputs(cfg), *(f for dep in deps for f in public_files(dep))]
            ok = cache.valid(name, hash_json(key(name)), public_files(name), inputs)
            # A finished upstream output that is itself stale makes this one stale.
            up_to_date[name] = ok and all(
                is_up_to_date(dep)
                for dep in deps
                if all(f.is_file() for f in public_files(dep))
            )
        return up_to_date[name]

    todo: list[str] = []

    def need(name: str) -> None:
        if name in todo or is_up_to_date(name):
            return
        for dep in outputs[name].deps(cfg):
            need(dep)
        todo.append(name)

    for name in want:
        need(name)
        if name not in todo:
            logger.info("Reuse cached %s outputs", name)

    # Outputs nobody asked for are built in a private directory and thrown away.
    layout: Layout = {}
    pending = list(want)
    while pending:
        name = pending.pop()
        if name in layout:
            continue
        root = INTERNAL if name in todo and name not in want else OUT
        layout[name] = root / outputs[name].dirname(cfg)
        pending.extend(outputs[name].deps(cfg))

    try:
        executor: Executor = (
            create_process_executor(max_workers=cfg.pool_size, fallback_to_threads=True)
            if todo and cfg.pool_size > 1
            else SynchronousExecutor()
        )
        with executor:
            base = [name for name in todo if name in BASE]
            if base:
                build_base(cfg, base, layout, cache, executor)
            for name in todo:
                if name in BUILDERS:
                    BUILDERS[name](cfg, layout, executor)
            cjk_todo = [out for out in cjk_outputs if out.name in todo]
            if cjk_todo:
                cjk.build(cfg, layout, executor, cjk_todo)
        for name in todo:
            require_files(outputs[name].files(cfg, layout[name]), name)
    finally:
        shutil.rmtree(TEMP, ignore_errors=True)

    if cfg.cleanup:
        shutil.rmtree(OUT / ".cache", ignore_errors=True)

    for name in want:
        pattern = "*.ttf" if name in {o.name for o in cjk_outputs} else "*"
        prune(layout[name], outputs[name].files(cfg, layout[name]), pattern)
        cache.record(name, hash_json(key(name)))
    write_json(OUT / "build-config.json", cfg.to_build_record(), indent=4, atomic=True)
    cache.save()

    if cfg.archive:
        archive_outputs(
            cfg, {name: outputs[name].files(cfg, layout[name]) for name in want}
        )
    if cfg.qa:
        run_googlefonts_qa(cfg)
    log_build_finish(cfg, started, built_cjk=bool(cjk_outputs))


def build_base(
    cfg: ResolvedConfig,
    names: list[str],
    layout: Layout,
    cache: Cache,
    executor: Executor,
) -> None:
    """Compile once, then name and tidy every font of the requested base formats."""
    modules = {"variable": variable, "ttf": ttf, "otf": otf}
    started_at = log_task(
        TaskName.GFTOOLS, "Build %s", ", ".join(modules[n].dirname(cfg) for n in names)
    )
    try:
        raw = compile_base(cfg, names, executor, cache)
        for name in names:
            layout[name].mkdir(parents=True, exist_ok=True)
        # One job list for all formats, so they share the executor without waiting.
        jobs = [
            job
            for name in names
            for job in modules[name].jobs(cfg, layout[name], raw[name])
        ]
        run_jobs(executor, _call, jobs)
    finally:
        shutil.rmtree(TEMP / "fontmake", ignore_errors=True)
    log_task_complete(
        started_at,
        ", ".join(f"{modules[n].dirname(cfg)}: {len(raw[n])}" for n in names),
    )


def _call(job: Callable[[], Path]) -> Path:
    """Module-level so process pools can pickle it."""
    return job()


def log_build_start(cfg: ResolvedConfig) -> float:
    from scripts.pipeline.outputs import target_styles

    cjk_entries = cfg.get_selected_cjk_entries()
    cjk_summary = "off"
    if cjk_entries:
        locales = ", ".join(entry.display_name for entry in cjk_entries)
        cjk_summary = f"{cfg.cjk_output_format} ({locales})"
    options = [
        label
        for enabled, label in (
            (cfg.use_hinted, "hinting"),
            (cfg.enable_ligature, "ligatures"),
        )
        if enabled
    ]
    styles = target_styles(cfg)
    details = [
        f"  Formats: {', '.join(item.upper() for item in cfg.formats)}",
        f"  Styles: {', '.join(styles) if styles else 'all'}",
        f"  Options: {', '.join(options) or 'none'}",
        f"  Nerd Font: {'on' if cfg.nerd_font.enable else 'off'}",
        f"  CJK: {cjk_summary}",
        f"  Cache: {'on' if cfg.cache else 'off'}",
    ]
    if cfg.archive:
        details.append("  Archive: on")
    if cfg.width != "default":
        details.append(
            f"  Width: {cfg.width} ({cfg.glyph_width} -> {cfg.get_target_width()}, "
            f"suffix {cfg.get_width_name()})"
        )
    if cfg.line_height != 1:
        details.append(f"  Line height: {cfg.line_height:g}")
    log_task(
        TaskName.BUILD,
        "%s %s\n%s",
        cfg.family_name,
        cfg.version_str.removeprefix("Version "),
        "\n".join(details),
    )
    return time.time()


def log_build_finish(cfg: ResolvedConfig, started: float, *, built_cjk: bool) -> None:
    freeze = cfg.freeze_config_str or "default config"
    cjk_locales = (
        ", ".join(entry.locale_name for entry in cfg.get_selected_cjk_entries())
        or "none"
    )
    log_task(
        TaskName.BUILD,
        "Build completed, took %.2fs:\n"
        "  Directory: %s\n"
        "  Family: %s\n"
        "  Width: %s units\n"
        "  Feature configuration: %s\n"
        "  Nerd Font: %s\n"
        "  CJK: %s (%s)",
        time.time() - started,
        OUT.resolve(),
        cfg.family_name,
        cfg.get_target_width(),
        freeze,
        "built" if cfg.nerd_font.enable else "not built",
        cjk_locales,
        "built" if built_cjk else "not built",
    )


def main(args: list[str] | None = None, version: str | None = None) -> None:
    from scripts.config.cli import parse_args

    resolved_version = version or version_tag()
    parsed_args = parse_args(args, version=resolved_version)
    use_debug_log_default = parsed_args.debug and ENVIRONMENT_VARIABLE not in environ
    if use_debug_log_default:
        environ[ENVIRONMENT_VARIABLE] = "DEBUG"
    try:
        configure_logging()
        cfg = BuildConfigResolver(version_tag=resolved_version).resolve(parsed_args)
        if parsed_args.dry:
            text = json.dumps(cfg.to_dict(), indent=4)
            print(text if is_ci() else f"resolved_config: {text}")
            return
        build(cfg)
    except BuildDependencyError as error:
        logger.error("Build failed: %s", error)
        raise SystemExit(1) from error
    finally:
        if use_debug_log_default:
            del environ[ENVIRONMENT_VARIABLE]
