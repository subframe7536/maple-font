from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from fontTools.designspaceLib import DesignSpaceDocument

from scripts.feature.compiler import generate_fea_string
from scripts.task.base import Task
from scripts.task.designspace.convert import (
    PreparedGlyphsSource,
    convert_glyphs_source,
    infer_source_style,
    prepare_static_source,
)
from scripts.utils.files import write_json
from scripts.utils.logging import TaskName, log_task, logger

if TYPE_CHECKING:
    import argparse

__all__ = [
    "DesignspaceTask",
    "write_designspace_source",
]
SOURCE_ISSUE_REPORT = Path("fonts/source-issues.json")


class SourceCompatibilityError(RuntimeError):
    """Raised after all generated source issues have been written."""


def write_source_issue_report(
    sources: tuple[PreparedGlyphsSource, ...],
) -> Path | None:
    """Write one deterministic report for every converted source."""
    error_count = sum(len(source.errors) for source in sources)
    if error_count == 0:
        SOURCE_ISSUE_REPORT.unlink(missing_ok=True)
        return None

    SOURCE_ISSUE_REPORT.parent.mkdir(parents=True, exist_ok=True)
    ordered_sources = sorted(
        sources,
        key=lambda source: 0 if source.style == "regular" else 1,
    )
    write_json(
        SOURCE_ISSUE_REPORT,
        {
            source.style: {
                "source": source.source_path.as_posix(),
                "reused_regular_master_layers": [],
                "errors": list(source.errors),
            }
            for source in ordered_sources
        },
    )
    logger.info(
        "Wrote source compatibility report: path=%s, errors=%s",
        SOURCE_ISSUE_REPORT,
        error_count,
    )
    return SOURCE_ISSUE_REPORT


def validate_source_reports(sources: tuple[PreparedGlyphsSource, ...]) -> None:
    report_path = write_source_issue_report(sources)
    if any(source.errors for source in sources):
        raise SourceCompatibilityError(
            f"Glyphs source compatibility failed; see {report_path}"
        )


def write_designspace_source(
    prepared: PreparedGlyphsSource,
    output_dir: Path,
    designspace_name: str,
) -> Path:
    """Write one generated Designspace/UFO tree."""
    output_dir.mkdir(parents=True, exist_ok=True)
    designspace_path = output_dir / designspace_name
    prepared.designspace.path = str(designspace_path.resolve())

    for index, source in enumerate(prepared.designspace.sources):
        if source.font is None:
            raise ValueError(f"Converted source has no UFO font: {source.name}")
        filename = Path(source.filename or f"master-{index}.ufo").name
        ufo_path = output_dir / filename
        source.font.save(ufo_path, overwrite=True)
        source.font = None
        source.path = str(ufo_path.resolve())

    prepared.designspace.write(designspace_path.resolve())
    return designspace_path


def _generated_paths(
    prepared: PreparedGlyphsSource,
    designspace_path: Path,
) -> list[Path]:
    paths = [designspace_path]
    for source in prepared.designspace.sources:
        if source.filename is None:
            raise ValueError(f"Generated master has no filename: {source.name}")
        paths.append(designspace_path.parent / Path(source.filename).name)
    return paths


def _existing_generated_paths(
    glyphs_paths: list[Path],
    output_dir: Path,
) -> set[Path]:
    existing: set[Path] = set()
    for glyphs_path in glyphs_paths:
        designspace_path = output_dir / glyphs_path.with_suffix(".designspace").name
        if not designspace_path.is_file():
            continue
        existing.add(designspace_path)
        designspace = DesignSpaceDocument.fromfile(designspace_path)
        existing.update(
            output_dir / Path(source.filename).name
            for source in designspace.sources
            if source.filename is not None
        )
    return existing


def _install_generated_paths(
    staged: list[Path],
    output_dir: Path,
    obsolete: set[Path],
) -> None:
    backup_dir = staged[0].parent / ".backup"
    backup_dir.mkdir()
    targets = {output_dir / source_path.name for source_path in staged}
    backups: list[tuple[Path, Path]] = []
    installed: list[tuple[Path, Path]] = []
    try:
        for target_path in sorted(targets | obsolete):
            if not target_path.exists():
                continue
            backup_path = backup_dir / target_path.name
            os.replace(target_path, backup_path)
            backups.append((target_path, backup_path))
        for source_path in staged:
            target_path = output_dir / source_path.name
            os.replace(source_path, target_path)
            installed.append((target_path, source_path))
    except Exception:
        for target_path, source_path in reversed(installed):
            if target_path.exists():
                os.replace(target_path, source_path)
        for target_path, backup_path in reversed(backups):
            if backup_path.exists():
                os.replace(backup_path, target_path)
        raise


class DesignspaceTask(Task):
    def register(
        self, subparsers: argparse._SubParsersAction[argparse.ArgumentParser]
    ) -> argparse.ArgumentParser:
        parser = subparsers.add_parser(
            "designspace",
            help="Generate committed Designspace and UFO sources from Glyphs exports",
        )
        parser.add_argument(
            "--source-dir",
            type=Path,
            default=Path("sources"),
            help="Directory containing exported .glyphs files",
        )
        parser.add_argument(
            "--output-dir",
            type=Path,
            default=Path("sources"),
            help="Directory for generated Designspace and UFO sources",
        )
        return parser

    def run(self, args: argparse.Namespace) -> None:
        source_dir: Path = args.source_dir
        output_dir: Path = args.output_dir
        glyphs_paths = sorted(source_dir.glob("*.glyphs"))
        if not glyphs_paths:
            raise FileNotFoundError(f"No .glyphs exports found in {source_dir}")

        output_dir.mkdir(parents=True, exist_ok=True)
        existing_paths = _existing_generated_paths(glyphs_paths, output_dir)
        prepared_list: list[PreparedGlyphsSource] = []
        for glyphs_path in glyphs_paths:
            log_task(TaskName.DESIGNSPACE, "Converting %s", glyphs_path.name)
            style = infer_source_style(glyphs_path)
            feature_source = generate_fea_string(
                is_italic=style == "italic",
                is_cn=False,
            )
            prepared_list.append(
                prepare_static_source(
                    convert_glyphs_source(
                        glyphs_path,
                        style,
                        feature_source=feature_source,
                    )
                )
            )
        prepared_sources = tuple(prepared_list)
        validate_source_reports(prepared_sources)
        with tempfile.TemporaryDirectory(prefix=".designspace-", dir=output_dir) as tmp:
            staging_dir = Path(tmp)
            staged_paths: list[Path] = []
            seen_names: set[str] = set()
            for prepared in prepared_sources:
                designspace_name = prepared.source_path.with_suffix(
                    ".designspace"
                ).name.replace("[wght]", "")
                designspace_path = write_designspace_source(
                    prepared,
                    staging_dir,
                    designspace_name,
                )
                DesignSpaceDocument.fromfile(designspace_path)
                generated = _generated_paths(prepared, designspace_path)
                collisions = seen_names.intersection(path.name for path in generated)
                if collisions:
                    names = ", ".join(sorted(collisions))
                    raise ValueError(f"Generated source names conflict: {names}")
                seen_names.update(path.name for path in generated)
                staged_paths.extend(generated)

            installed = {output_dir / path.name for path in staged_paths}
            _install_generated_paths(
                staged_paths,
                output_dir,
                existing_paths - installed,
            )

        for path in (output_dir / path.name for path in staged_paths):
            logger.info("Saved generated font source to %s", path)
