from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ReleaseProfile:
    id: str
    args: tuple[str, ...]
    family_suffix: str


@dataclass(frozen=True, slots=True)
class ReleaseWidth:
    id: str
    value: str
    family_suffix: str
    full_release: bool


@dataclass(frozen=True, slots=True)
class ReleaseLocale:
    id: str
    name: str


@dataclass(frozen=True, slots=True)
class ReleaseNFVariant:
    id: str
    args: tuple[str, ...]
    directory_name: str
    static_modes: tuple[str, ...]
    variable: bool
    locales: bool

    def manifest(self) -> dict[str, object]:
        return {
            "id": self.id,
            "args": list(self.args),
            "directory": self.directory_name,
            "static_modes": list(self.static_modes),
            "variable": self.variable,
            "locales": self.locales,
        }


@dataclass(frozen=True, slots=True)
class ReleaseArchiveSpec:
    directory: str
    suffix: str = ""


@dataclass(frozen=True, slots=True)
class ReleaseBuildStep:
    args: tuple[str, ...]
    archives: tuple[ReleaseArchiveSpec, ...]


@dataclass(frozen=True, slots=True)
class ReleaseTask:
    profile: ReleaseProfile
    width: ReleaseWidth

    @property
    def id(self) -> str:
        return f"bundle-{self.profile.id}-{self.width.id}"

    @property
    def family_name(self) -> str:
        return "MapleMono" + self.profile.family_suffix + self.width.family_suffix

    @property
    def base_archive_targets(self) -> tuple[str, ...]:
        return (
            BASE_ARCHIVE_TARGETS
            if self.width.full_release
            else COMPACT_BASE_ARCHIVE_TARGETS
        )

    @property
    def cjk_archive_targets(self) -> tuple[str, ...]:
        return (
            CJK_ARCHIVE_TARGETS
            if self.width.full_release
            else COMPACT_CJK_ARCHIVE_TARGETS
        )

    def archive_names(self) -> tuple[str, ...]:
        base_targets = tuple(
            f"{self.family_name}-{target}.zip" for target in self.base_archive_targets
        )
        cjk_targets = tuple(
            f"{self.family_name}-{target.format(locale=locale.name)}.zip"
            for locale in RELEASE_CJK_LOCALES
            for target in self.cjk_archive_targets
        )
        return (*base_targets, *cjk_targets)


RELEASE_PROFILES = (
    ReleaseProfile("default", ("--liga",), ""),
    ReleaseProfile("normal", ("--normal", "--liga"), "Normal"),
    ReleaseProfile("no-ligature", ("--no-liga",), "NL"),
    ReleaseProfile(
        "normal-no-ligature",
        ("--normal", "--no-liga"),
        "NormalNL",
    ),
)
RELEASE_WIDTHS = (
    ReleaseWidth("default", "default", "", True),
    ReleaseWidth("narrow", "narrow", "NR", False),
    ReleaseWidth("slim", "slim", "SL", False),
)
RELEASE_CJK_LOCALES = (
    ReleaseLocale("cn", "CN"),
    ReleaseLocale("tc", "TC"),
    ReleaseLocale("jp", "JP"),
    ReleaseLocale("kr", "KR"),
)
RELEASE_NF_VARIANTS = (
    ReleaseNFVariant(
        "nf",
        ("--nf",),
        "NF",
        ("hinted", "unhinted"),
        True,
        True,
    ),
    ReleaseNFVariant(
        "nfmono",
        ("--nf-mono",),
        "NFMono",
        ("unhinted",),
        False,
        False,
    ),
    ReleaseNFVariant(
        "nfpropo",
        ("--nf-propo",),
        "NFPropo",
        ("unhinted",),
        False,
        False,
    ),
)
RELEASE_DEFAULT_NF_VARIANT = RELEASE_NF_VARIANTS[0]
BASE_CORE_ARCHIVE_TARGETS = (
    "VF",
    "TTF",
    "TTF-AutoHint",
    "OTF",
    "Woff2",
)
BASE_NF_COMMON_ARCHIVE_TARGETS = (
    "NF",
    "NF-unhinted",
)
BASE_NF_EXTENDED_ARCHIVE_TARGETS = (
    "NF-VF",
    "NFMono-unhinted",
    "NFPropo-unhinted",
)
BASE_NF_ARCHIVE_TARGETS = (
    *BASE_NF_COMMON_ARCHIVE_TARGETS,
    *BASE_NF_EXTENDED_ARCHIVE_TARGETS,
)
BASE_ARCHIVE_TARGETS = (
    *BASE_CORE_ARCHIVE_TARGETS,
    *BASE_NF_ARCHIVE_TARGETS,
)
COMPACT_BASE_ARCHIVE_TARGETS = (
    *BASE_CORE_ARCHIVE_TARGETS,
    *BASE_NF_COMMON_ARCHIVE_TARGETS,
)
CJK_ARCHIVE_TARGETS = (
    "NF-{locale}-VF",
    "NF-{locale}",
    "NF-{locale}-unhinted",
)
COMPACT_CJK_ARCHIVE_TARGETS = ("NF-{locale}-unhinted",)


def release_tasks() -> tuple[ReleaseTask, ...]:
    return tuple(
        ReleaseTask(profile, width)
        for profile in RELEASE_PROFILES
        for width in RELEASE_WIDTHS
    )


def release_matrix() -> dict[str, list[str]]:
    # Queue longer builds first while runner slots are available.
    tasks = sorted(release_tasks(), key=lambda task: not task.width.full_release)
    return {"task": [task.id for task in tasks]}


def expected_release_archives() -> set[str]:
    return {
        archive_name
        for task in release_tasks()
        for archive_name in task.archive_names()
    }


def release_manifest() -> dict[str, Any]:
    return {
        "profiles": [
            {"id": profile.id, "family_suffix": profile.family_suffix}
            for profile in RELEASE_PROFILES
        ],
        "widths": [
            {
                "id": width.id,
                "value": width.value,
                "family_suffix": width.family_suffix,
                "release_mode": "full" if width.full_release else "compact",
            }
            for width in RELEASE_WIDTHS
        ],
        "nf_variants": [variant.manifest() for variant in RELEASE_NF_VARIANTS],
        "base": {
            "targets": list(BASE_ARCHIVE_TARGETS),
            "compact_targets": list(COMPACT_BASE_ARCHIVE_TARGETS),
        },
        "cjk": {
            "locales": [
                {"id": locale.id, "name": locale.name} for locale in RELEASE_CJK_LOCALES
            ],
            "targets": list(CJK_ARCHIVE_TARGETS),
            "compact_targets": list(COMPACT_CJK_ARCHIVE_TARGETS),
        },
        "archives": sorted(expected_release_archives()),
    }


def resolve_release_task(task_id: str) -> ReleaseTask:
    try:
        return next(task for task in release_tasks() if task.id == task_id)
    except StopIteration as error:
        raise ValueError(f"Unknown release task: {task_id}") from error


def release_build_steps(
    task: ReleaseTask,
    extra_args: tuple[str, ...] = (),
) -> tuple[ReleaseBuildStep, ...]:
    common = [
        *extra_args,
        *RELEASE_DEFAULT_NF_VARIANT.args,
        "--width",
        task.width.value,
        *task.profile.args,
    ]
    core_nf_args = ("--nf-variable",) if task.width.full_release else ("--no-nf",)
    core_directories = [
        "Variable",
        "TTF",
        "TTF-AutoHint",
        "OTF",
        "Woff2",
    ]
    if task.width.full_release:
        core_directories.append("Variable-NF")

    base_steps: tuple[ReleaseBuildStep, ...] = (
        ReleaseBuildStep(
            (*common, "--format", "variable,ttf,ttf-autohint,otf,woff2", "--hinted"),
            (ReleaseArchiveSpec("NF"),),
        ),
        ReleaseBuildStep(
            (
                *common,
                "--format",
                "variable,ttf,ttf-autohint,otf,woff2",
                "--no-hinted",
            ),
            (ReleaseArchiveSpec("NF", "-unhinted"),),
        ),
        ReleaseBuildStep(
            (
                *extra_args,
                *core_nf_args,
                "--width",
                task.width.value,
                *task.profile.args,
                "--format",
                "variable,ttf,ttf-autohint,otf,woff2",
                "--no-hinted",
            ),
            tuple(ReleaseArchiveSpec(directory) for directory in core_directories),
        ),
    )
    if task.width.full_release:
        base_steps = (
            *base_steps,
            *_release_nf_variant_steps(task, extra_args, RELEASE_NF_VARIANTS[1:]),
        )

    cjk_locales = ",".join(locale.id for locale in RELEASE_CJK_LOCALES)
    cjk = [*common, "--format", "ttf", "--cjk", cjk_locales]
    cjk_directories = tuple(
        f"{RELEASE_DEFAULT_NF_VARIANT.directory_name}-{locale.name}"
        for locale in RELEASE_CJK_LOCALES
    )
    cjk_unhinted_step = ReleaseBuildStep(
        (
            *cjk,
            "--no-hinted",
            "--no-cjk-hinted",
        ),
        tuple(
            ReleaseArchiveSpec(directory, "-unhinted") for directory in cjk_directories
        ),
    )
    if not task.width.full_release:
        return (*base_steps, cjk_unhinted_step)

    return (
        base_steps[0],
        ReleaseBuildStep(
            (
                *cjk,
                "--hinted",
            ),
            tuple(ReleaseArchiveSpec(directory) for directory in cjk_directories),
        ),
        base_steps[1],
        cjk_unhinted_step,
        *base_steps[2:],
        ReleaseBuildStep(
            (
                *extra_args,
                "--nf-variable",
                "--width",
                task.width.value,
                *task.profile.args,
                "--format",
                "variable",
                "--cjk",
                cjk_locales,
                "--cjk-variable",
                "--no-hinted",
                "--no-cjk-hinted",
            ),
            tuple(
                ReleaseArchiveSpec(f"Variable-{directory}")
                for directory in cjk_directories
            ),
        ),
    )


def _release_nf_variant_steps(
    task: ReleaseTask,
    extra_args: tuple[str, ...],
    variants: tuple[ReleaseNFVariant, ...],
) -> tuple[ReleaseBuildStep, ...]:
    return tuple(
        ReleaseBuildStep(
            (
                *extra_args,
                *variant.args,
                "--width",
                task.width.value,
                *task.profile.args,
                "--format",
                "ttf",
                "--no-hinted",
            ),
            (ReleaseArchiveSpec(variant.directory_name, "-unhinted"),),
        )
        for variant in variants
    )


__all__ = [
    "BASE_ARCHIVE_TARGETS",
    "BASE_CORE_ARCHIVE_TARGETS",
    "BASE_NF_ARCHIVE_TARGETS",
    "BASE_NF_COMMON_ARCHIVE_TARGETS",
    "BASE_NF_EXTENDED_ARCHIVE_TARGETS",
    "CJK_ARCHIVE_TARGETS",
    "COMPACT_BASE_ARCHIVE_TARGETS",
    "COMPACT_CJK_ARCHIVE_TARGETS",
    "RELEASE_CJK_LOCALES",
    "RELEASE_DEFAULT_NF_VARIANT",
    "RELEASE_NF_VARIANTS",
    "RELEASE_PROFILES",
    "RELEASE_WIDTHS",
    "ReleaseArchiveSpec",
    "ReleaseBuildStep",
    "ReleaseLocale",
    "ReleaseNFVariant",
    "ReleaseProfile",
    "ReleaseTask",
    "ReleaseWidth",
    "expected_release_archives",
    "release_build_steps",
    "release_manifest",
    "release_matrix",
    "release_tasks",
    "resolve_release_task",
]
