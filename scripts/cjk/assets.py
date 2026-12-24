from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.cjk.cache import (
    ArchiveDigestMismatch,
    published_digest,
    static_base_cache_prefix,
    static_hash_path,
    variable_base_cache_name,
    variable_hash_path,
    variable_paths,
    verify_static_archive,
    verify_variable_archive,
)
from scripts.utils.downloads import download_zip_and_extract
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Callable

    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.config.base import ResolvedCJKBuildEntry
    from scripts.config.normalize import BuiltinCJKLocaleId


CJK_BASE_DOWNLOAD_LOCALES = frozenset(("cn", "jp", "tc", "kr"))


def _quarantine_stale_archive(path: Path) -> None:
    """Preserve outdated managed archives without retrying them on every build."""
    stale = path.with_suffix(".stale.zip")
    try:
        if not stale.exists() and not path.is_symlink():
            path.rename(stale)
    except OSError as error:
        logger.debug("Cannot move stale archive %s: %s", path, error)


def install_files(staged: Path, targets: list[Path]) -> None:
    """Install a complete batch on one filesystem, rolling back failed swaps."""
    if not targets or any(not (staged / p.name).stat().st_size for p in targets):
        raise ValueError("Incomplete CJK base")
    backup = staged / ".backup"
    backup.mkdir()
    installed: list[Path] = []
    try:
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target.replace(backup / target.name)
            installed.append(target)
            (staged / target.name).replace(target)
    except BaseException:
        for target in reversed(installed):
            previous = backup / target.name
            if previous.exists():
                previous.replace(target)
            else:
                target.unlink(missing_ok=True)
        raise


def static_base_dir(config: CJKBuildConfig) -> Path:
    """Return the static CJK base directory for one resolved configuration."""
    return config.output.dir / config.output.static_dir


def static_style_names(static_dir: Path, prefix: str) -> set[str]:
    """Return the available static style names for a CJK base directory."""
    if not static_dir.is_dir():
        return set()
    marker = f"{prefix}-"
    return {
        font.stem.removeprefix(marker)
        for font in static_dir.glob("*.ttf")
        if font.name.startswith(marker)
    }


class CJKBaseArchiveStore:
    """Install validated local or remote CJK base archives into their output paths."""

    def __init__(
        self,
        github_mirror: str,
        *,
        on_before_replace: Callable[[list[str], tuple[str, ...]], None] | None = None,
    ) -> None:
        self.github_mirror = github_mirror
        self.on_before_replace = on_before_replace

    def _invalidate_records(
        self, names: list[str], *, prefixes: tuple[str, ...] = ()
    ) -> None:
        if self.on_before_replace is not None:
            self.on_before_replace(names, prefixes)

    def _install_static_archive(
        self,
        config: CJKBuildConfig,
        archive: Path,
        url: str | None,
        required: tuple[str, ...],
    ) -> bool:
        output_dir = static_base_dir(config)

        def validate(extracted: Path, path: Path) -> None:
            verify_static_archive(
                path, static_hash_path(config), extracted_dir=extracted
            )
            if any(not (extracted / filename).is_file() for filename in required):
                raise ValueError("Static archive lacks requested styles")

        output_dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=f".{output_dir.name}-static-", dir=output_dir.parent
        ) as temporary_dir:
            extracted_dir = Path(temporary_dir) / "files"
            if not download_zip_and_extract(
                f"{config.locale_name} static CJK base font",
                url,
                archive,
                extracted_dir,
                github_mirror=self.github_mirror,
                preserve_archive=url is None,
                validate_output=validate if url else None,
            ):
                return False
            # Let local digest mismatches reach the quarantine handler.
            if url is None:
                validate(extracted_dir, archive)
            self._invalidate_records([], prefixes=(static_base_cache_prefix(config),))
            if output_dir.exists():
                backup_dir = Path(temporary_dir) / "backup"
                output_dir.replace(backup_dir)
                try:
                    extracted_dir.replace(output_dir)
                except BaseException:
                    backup_dir.replace(output_dir)
                    raise
            else:
                extracted_dir.replace(output_dir)
            output_dir.chmod(0o755)
        return True

    def _install_variable_archive(
        self,
        config: CJKBuildConfig,
        archive: Path,
        url: str | None,
    ) -> bool:
        expected_paths = variable_paths(config)
        output_dir = config.output.dir

        def validate(extracted: Path, path: Path) -> None:
            verify_variable_archive(
                path,
                variable_hash_path(config),
                tuple(p.name for p in expected_paths),
                extracted_dir=extracted,
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=f".{output_dir.name}-variable-", dir=output_dir
        ) as temporary_dir:
            extracted_dir = Path(temporary_dir) / "files"
            if not download_zip_and_extract(
                f"{config.locale_name} variable CJK base font",
                url,
                archive,
                extracted_dir,
                github_mirror=self.github_mirror,
                preserve_archive=url is None,
                validate_output=validate if url else None,
            ):
                return False
            if url is None:
                validate(extracted_dir, archive)
            self._invalidate_records(
                [variable_base_cache_name(config)],
                prefixes=(static_base_cache_prefix(config),),
            )
            install_files(extracted_dir, list(expected_paths))
        return True

    def install_static_base(
        self,
        locale: BuiltinCJKLocaleId,
        config: CJKBuildConfig,
        *,
        styles: list[str] | None = None,
        remote: bool | None = None,
    ) -> bool:
        required = tuple(
            f"{config.naming.static_file_prefix}-{style}.ttf" for style in styles or ()
        )
        return self._install_base(locale, config, "static", remote, required)

    def ensure_variable_base(
        self, entry: ResolvedCJKBuildEntry, *, remote: bool | None = None
    ) -> bool:
        """Populate a preset's reusable variable base from a verified archive."""
        locale = entry.download_locale
        if locale is None:
            return False
        return self._install_base(locale, entry.build_config, "variable", remote)

    def _install_base(
        self,
        locale: BuiltinCJKLocaleId,
        config: CJKBuildConfig,
        kind: Literal["static", "variable"],
        remote: bool | None,
        required: tuple[str, ...] = (),
    ) -> bool:
        if locale not in CJK_BASE_DOWNLOAD_LOCALES or not published_digest(
            config, kind
        ):
            return False
        output = config.output
        filename = (
            output.archive_name if kind == "static" else output.variable_archive_name
        )
        managed = output.dir / filename

        def install(archive: Path, url: str | None = None) -> bool:
            try:
                if kind == "static":
                    return self._install_static_archive(config, archive, url, required)
                return self._install_variable_archive(config, archive, url)
            except (OSError, ValueError) as error:
                # Never move an archive supplied in the working directory.
                if (
                    url is None
                    and archive == managed
                    and isinstance(error, ArchiveDigestMismatch)
                ):
                    _quarantine_stale_archive(archive)
                logger.warning(
                    "Invalid CJK base archive: %s: %s", url or archive, error
                )
                return False

        if remote is not True:
            for archive in dict.fromkeys((managed, Path.cwd() / filename)):
                if archive.is_file() and install(archive):
                    logger.info("Reuse local CJK base archive: %s", archive)
                    return True
        if remote is False:
            return False
        url = (
            "https://github.com/subframe7536/maple-font/releases/download/"
            f"cjk-base/{locale}-base-{kind}.zip"
        )
        return install(managed, url)
