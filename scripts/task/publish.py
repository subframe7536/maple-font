from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.task.matrix import (
    BASE_ARCHIVE_TARGETS,
    BASE_CORE_ARCHIVE_TARGETS,
    BASE_NF_ARCHIVE_TARGETS,
    BASE_NF_COMMON_ARCHIVE_TARGETS,
    BASE_NF_EXTENDED_ARCHIVE_TARGETS,
    CJK_ARCHIVE_TARGETS,
    COMPACT_BASE_ARCHIVE_TARGETS,
    COMPACT_CJK_ARCHIVE_TARGETS,
    RELEASE_CJK_LOCALES,
    RELEASE_DEFAULT_NF_VARIANT,
    RELEASE_NF_VARIANTS,
    RELEASE_PROFILES,
    RELEASE_WIDTHS,
    ReleaseArchiveSpec,
    ReleaseBuildStep,
    ReleaseLocale,
    ReleaseNFVariant,
    ReleaseProfile,
    ReleaseTask,
    ReleaseWidth,
    expected_release_archives,
    release_build_steps,
    release_manifest,
    release_matrix,
    release_tasks,
    resolve_release_task,
)
from scripts.utils.files import archive_fonts
from scripts.utils.logging import logger
from scripts.utils.process import is_ci
from scripts.utils.version import parse_version_tag, version_tag

if TYPE_CHECKING:
    import argparse

RELEASE_ASSET_DIR = Path("release")
RELEASE_TASK_DIR = Path("release-task")
BUILD_ARCHIVE_DIR = Path("fonts/archive")


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]):
    parser = subparsers.add_parser(
        "publish", help="Build and publish GitHub Release font archives"
    )
    actions = parser.add_subparsers(dest="publish_action", required=True)

    actions.add_parser("matrix", help="Print a GitHub Actions release task matrix")

    build_parser = actions.add_parser("build", help="Run one release build task")
    build_parser.add_argument("task", help="Task id emitted by the matrix command")
    build_parser.add_argument(
        "--build-args",
        default="",
        help="Additional build.py arguments used by workflow dispatch",
    )

    validate_parser = actions.add_parser(
        "validate",
        help="Validate a release tag, project version, and peeled commit SHA",
    )
    validate_parser.add_argument(
        "--tag",
        help="Git tag to validate (defaults to the unique tag pointing at HEAD)",
    )
    validate_parser.add_argument(
        "--require-head",
        action="store_true",
        help="Require HEAD to match the peeled commit SHA of the release tag",
    )

    release_parser = actions.add_parser(
        "release", help="Validate assets and create a draft GitHub Release"
    )
    release_parser.add_argument(
        "--write",
        action="store_true",
        help="Write changelog to release note file (auto write in CI)",
    )
    release_parser.add_argument(
        "--tag",
        help="Git tag to publish (defaults to the unique tag pointing at HEAD)",
    )
    return parser


def collect_release_task_archives(
    task: ReleaseTask,
    archive_dir: Path = BUILD_ARCHIVE_DIR,
    output_dir: Path = RELEASE_TASK_DIR,
) -> None:
    shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True)
    missing = [
        name for name in task.archive_names() if not (archive_dir / name).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            f"Release task {task.id} did not produce: {', '.join(missing)}"
        )
    for archive_name in task.archive_names():
        shutil.copy2(archive_dir / archive_name, output_dir / archive_name)


def archive_release_step(task: ReleaseTask, step: ReleaseBuildStep) -> None:
    BUILD_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    for archive in step.archives:
        source_dir = BUILD_ARCHIVE_DIR.parent / archive.directory
        if not source_dir.is_dir():
            raise FileNotFoundError(
                f"Release task {task.id} output directory is missing: {source_dir}"
            )
        archive_fonts(
            source_dir,
            str(BUILD_ARCHIVE_DIR),
            task.family_name,
            archive.suffix,
            str(BUILD_ARCHIVE_DIR.parent / "build-config.json"),
        )


def build_release_task(task_id: str, build_args: str = "") -> None:
    from scripts.pipeline.build import main as build_main

    task = resolve_release_task(task_id)
    for build_step in release_build_steps(task, tuple(shlex.split(build_args))):
        build_main(list(build_step.args))
        archive_release_step(task, build_step)
    collect_release_task_archives(task)


def prepare_release_assets(release_dir: Path = RELEASE_ASSET_DIR) -> None:
    archives = sorted(release_dir.rglob("*.zip"), key=lambda path: path.name)
    archive_names = [path.name for path in archives]
    if len(archive_names) != len(set(archive_names)):
        raise ValueError("Release assets contain duplicate archive names")

    expected = expected_release_archives()
    actual = set(archive_names)
    if actual != expected:
        missing = ", ".join(sorted(expected - actual)) or "none"
        unexpected = ", ".join(sorted(actual - expected)) or "none"
        raise ValueError(
            f"Release archive mismatch; missing: {missing}; unexpected: {unexpected}"
        )

    (release_dir / "release-manifest.json").write_text(
        json.dumps(release_manifest(), indent=2) + "\n",
        encoding="utf-8",
    )


def get_output(cmd: list[str]) -> str:
    return subprocess.check_output(cmd).decode("utf-8").strip()


def resolve_release_commit(tag: str) -> str:
    try:
        return get_output(
            ["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"]
        )
    except subprocess.CalledProcessError as error:
        raise ValueError(f"Unknown release tag: {tag}") from error


def resolve_release_tags(tag: str | None) -> tuple[str, str]:
    if tag is not None:
        resolve_release_commit(tag)
    else:
        tags = get_output(["git", "tag", "--points-at", "HEAD"]).splitlines()
        if not tags:
            raise ValueError("No release tag points at HEAD; pass --tag explicitly")
        if len(tags) > 1:
            raise ValueError(
                "Multiple release tags point at HEAD; pass --tag explicitly: "
                + ", ".join(tags)
            )
        tag = tags[0]

    prev_tag = get_output(
        ["git", "describe", "--tags", "--match", "v*", "--abbrev=0", f"{tag}^"]
    )
    return prev_tag, tag


def validate_release_target(
    tag: str | None = None,
    *,
    require_head_match: bool = False,
) -> tuple[str, str, str]:
    """Validate release tag, previous tag, project version, and peeled commit SHA."""
    prev_tag, resolved_tag = resolve_release_tags(tag)
    commit_sha = resolve_release_commit(resolved_tag)
    expected_tag = version_tag()
    try:
        tags_match = parse_version_tag(resolved_tag) == parse_version_tag(expected_tag)
    except ValueError:
        tags_match = False
    if not tags_match:
        raise ValueError(
            f"Release tag {resolved_tag} does not match the project version tag {expected_tag}"
        )
    if require_head_match:
        head_sha = get_output(["git", "rev-parse", "HEAD"])
        if head_sha != commit_sha:
            raise ValueError(
                f"HEAD ({head_sha}) does not match release tag {resolved_tag} ({commit_sha})"
            )
    return prev_tag, resolved_tag, commit_sha


def publish(write: bool, tag: str | None = None, dry: bool = not is_ci()):
    prev_tag, tag, _ = validate_release_target(tag)
    logger.info("Publish release: previous_tag=%s, tag=%s", prev_tag, tag)

    changelog = get_output(
        ["git", "log", "--pretty=format:- %s\n%b", f"{prev_tag}..{tag}"]
    )

    template_path = Path(".github/release_template.md")
    notes_path = template_path if write else RELEASE_ASSET_DIR / "release-notes.md"
    title = " ".join(part.capitalize() for part in tag.split("-"))
    archive_args = (
        ["release/*.zip"]
        if dry
        else sorted(path.as_posix() for path in RELEASE_ASSET_DIR.rglob("*.zip"))
    )
    cmd = [
        "gh",
        "release",
        "create",
        tag,
        *archive_args,
        "release/release-manifest.json",
        "--verify-tag",
        "--notes-file",
        notes_path.as_posix(),
        "-t",
        title,
        "--draft",
    ]

    template = template_path.read_text(encoding="utf-8").replace(
        "<!-- changelog -->", changelog
    )
    template = template.replace(
        "https://<url>",
        f"https://github.com/subframe7536/maple-font/releases/download/{tag}",
    )

    if dry:
        if write:
            notes_path.write_text(template, encoding="utf-8")
        print(f"changelog:\n{changelog}\n\nRun command: {' '.join(cmd)}")
    else:
        prepare_release_assets()
        notes_path.parent.mkdir(parents=True, exist_ok=True)
        notes_path.write_text(template, encoding="utf-8")
        subprocess.run(cmd, check=True)


def run(args: argparse.Namespace) -> None:
    if args.publish_action == "matrix":
        print(json.dumps(release_matrix(), separators=(",", ":")))
    elif args.publish_action == "build":
        build_release_task(args.task, args.build_args)
    elif args.publish_action == "validate":
        prev_tag, resolved_tag, commit_sha = validate_release_target(
            args.tag,
            require_head_match=args.require_head,
        )
        print(
            json.dumps(
                {"tag": resolved_tag, "prev_tag": prev_tag, "sha": commit_sha},
                separators=(",", ":"),
            )
        )
    else:
        publish(args.write, args.tag)


__all__ = [
    "BASE_ARCHIVE_TARGETS",
    "BASE_CORE_ARCHIVE_TARGETS",
    "BASE_NF_ARCHIVE_TARGETS",
    "BASE_NF_COMMON_ARCHIVE_TARGETS",
    "BASE_NF_EXTENDED_ARCHIVE_TARGETS",
    "BUILD_ARCHIVE_DIR",
    "CJK_ARCHIVE_TARGETS",
    "COMPACT_BASE_ARCHIVE_TARGETS",
    "COMPACT_CJK_ARCHIVE_TARGETS",
    "RELEASE_ASSET_DIR",
    "RELEASE_CJK_LOCALES",
    "RELEASE_DEFAULT_NF_VARIANT",
    "RELEASE_NF_VARIANTS",
    "RELEASE_PROFILES",
    "RELEASE_TASK_DIR",
    "RELEASE_WIDTHS",
    "ReleaseArchiveSpec",
    "ReleaseBuildStep",
    "ReleaseLocale",
    "ReleaseNFVariant",
    "ReleaseProfile",
    "ReleaseTask",
    "ReleaseWidth",
    "archive_release_step",
    "build_release_task",
    "collect_release_task_archives",
    "expected_release_archives",
    "get_output",
    "prepare_release_assets",
    "publish",
    "register_parser",
    "release_build_steps",
    "release_manifest",
    "release_matrix",
    "release_tasks",
    "resolve_release_commit",
    "resolve_release_tags",
    "resolve_release_task",
    "run",
    "validate_release_target",
]
