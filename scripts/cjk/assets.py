from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.cjk.cache import (
    ArchiveDigestMismatch,
    published_digest,
    static_hash_path,
    variable_hash_path,
    variable_paths,
    verify_static_archive,
    verify_variable_archive,
)
from scripts.utils.downloads import download_zip_and_extract
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from scripts.cjk.config import CJKBuildConfig
    from scripts.config.base import BuiltinCJKLocaleId, ResolvedCJKBuildEntry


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

    def __init__(self, github_mirror: str) -> None:
        self.github_mirror = github_mirror

    @staticmethod
    def _archive_name(locale: BuiltinCJKLocaleId, kind: str) -> str:
        return f"{locale}-base-{kind}.zip"

    @classmethod
    def _download_url(cls, locale: BuiltinCJKLocaleId, kind: str) -> str:
        return (
            "https://github.com/subframe7536/maple-font/"
            + f"releases/download/cjk-base/{cls._archive_name(locale, kind)}"
        )

    def _install_static_archive(
        self,
        archive: Path,
        expected_hash: Path,
        output_dir: Path,
        name: str,
        url: str | None,
        required: tuple[str, ...] = (),
    ) -> bool:
        with tempfile.TemporaryDirectory(
            prefix=f".{output_dir.name}-static-", dir=output_dir.parent
        ) as temporary_dir:
            extracted_dir = Path(temporary_dir) / "files"
            if not download_zip_and_extract(
                name,
                url,
                archive,
                extracted_dir,
                github_mirror=self.github_mirror,
                preserve_archive=url is None,
            ):
                return False
            verify_static_archive(archive, expected_hash, extracted_dir=extracted_dir)
            if any(not (extracted_dir / filename).is_file() for filename in required):
                raise ValueError("Static archive lacks requested styles")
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
        archive: Path,
        expected_hash: Path,
        expected_paths: tuple[Path, Path],
        output_dir: Path,
        locale_name: str,
        url: str | None,
    ) -> bool:
        with tempfile.TemporaryDirectory(
            prefix=f".{output_dir.name}-variable-", dir=output_dir
        ) as temporary_dir:
            extracted_dir = Path(temporary_dir) / "files"
            if not download_zip_and_extract(
                f"{locale_name} variable CJK base font",
                url,
                archive,
                extracted_dir,
                github_mirror=self.github_mirror,
                preserve_archive=url is None,
            ):
                return False
            verify_variable_archive(
                archive,
                expected_hash,
                tuple(path.name for path in expected_paths),
                extracted_dir=extracted_dir,
            )
            install_files(extracted_dir, list(expected_paths))
        return True

    def _install_local_archive(
        self, local_archive: Path, archive_name: str, output_dir: Path, installer
    ) -> bool:
        del archive_name, output_dir
        return installer(local_archive)

    def install_static_base(
        self,
        locale: BuiltinCJKLocaleId,
        config: CJKBuildConfig,
        *,
        styles: list[str] | None = None,
        remote: bool | None = None,
    ) -> bool:
        output_dir = static_base_dir(config)
        if locale not in CJK_BASE_DOWNLOAD_LOCALES:
            return False
        output_dir.parent.mkdir(parents=True, exist_ok=True)
        archive_name = self._archive_name(locale, "static")
        expected_hash = static_hash_path(config)
        required = tuple(
            f"{config.naming.static_file_prefix}-{style}.ttf" for style in styles or ()
        )
        candidates = list(
            dict.fromkeys(
                [
                    config.output.dir / config.output.archive_name,
                    Path.cwd() / config.output.archive_name,
                ]
            )
        )
        if remote is not True:
            for local_archive in candidates:
                if not local_archive.is_file():
                    continue
                try:
                    if self._install_local_archive(
                        local_archive,
                        archive_name,
                        output_dir,
                        lambda archive: self._install_static_archive(
                            archive,
                            expected_hash,
                            output_dir,
                            f"{config.locale_name} local static CJK base font",
                            None,
                            required,
                        ),
                    ):
                        logger.info(
                            "Reuse local CJK static base archive: locale=%s",
                            config.locale_name,
                        )
                        return True
                except (OSError, ValueError) as error:
                    if (
                        isinstance(error, ArchiveDigestMismatch)
                        and local_archive
                        == config.output.dir / config.output.archive_name
                    ):
                        _quarantine_stale_archive(local_archive)
                    logger.warning(
                        "Local CJK static base archive is invalid; locale=%s, path=%s, error=%s",
                        config.locale_name,
                        local_archive,
                        error,
                    )
        if remote is False or not published_digest(config, "static"):
            return False
        try:
            with tempfile.TemporaryDirectory(
                prefix=f".{output_dir.name}-remote-static-", dir=output_dir.parent
            ) as temporary_dir:
                archive = Path(temporary_dir) / archive_name
                if not self._install_static_archive(
                    archive,
                    expected_hash,
                    output_dir,
                    f"{config.locale_name} static CJK base font",
                    self._download_url(locale, "static"),
                    required,
                ):
                    return False
                persisted_archive = config.output.dir / config.output.archive_name
                if archive.is_file():
                    archive.replace(persisted_archive)
            logger.info(
                "Downloaded CJK static base archive: locale=%s", config.locale_name
            )
            return True
        except (OSError, ValueError) as error:
            logger.warning(
                "Downloaded CJK static base archive is invalid: locale=%s, error=%s",
                config.locale_name,
                error,
            )
            return False

    def ensure_variable_base(
        self, entry: ResolvedCJKBuildEntry, *, remote: bool | None = None
    ) -> bool:
        """Populate a preset's reusable variable base from a verified archive."""
        locale = entry.download_locale
        config = entry.build_config
        if locale is None or locale not in CJK_BASE_DOWNLOAD_LOCALES:
            return False
        expected_hash = variable_hash_path(config)
        if not published_digest(config, "variable"):
            return False
        output_dir = config.output.dir
        output_dir.mkdir(parents=True, exist_ok=True)
        archive_name = self._archive_name(locale, "variable")
        expected_paths = variable_paths(config)

        candidates = list(
            dict.fromkeys(
                [
                    output_dir / config.output.variable_archive_name,
                    Path.cwd() / config.output.variable_archive_name,
                ]
            )
        )
        if remote is not True:
            for local_archive in candidates:
                if not local_archive.is_file():
                    continue
                try:
                    if self._install_local_archive(
                        local_archive,
                        archive_name,
                        output_dir,
                        lambda copy: self._install_variable_archive(
                            copy,
                            expected_hash,
                            expected_paths,
                            output_dir,
                            config.locale_name,
                            None,
                        ),
                    ):
                        logger.info(
                            "Reuse local CJK variable base archive: locale=%s",
                            config.locale_name,
                        )
                        return True
                except (OSError, ValueError) as error:
                    if (
                        isinstance(error, ArchiveDigestMismatch)
                        and local_archive
                        == output_dir / config.output.variable_archive_name
                    ):
                        _quarantine_stale_archive(local_archive)
                    logger.warning(
                        "Local CJK variable base archive is invalid; locale=%s, path=%s, error=%s",
                        config.locale_name,
                        local_archive,
                        error,
                    )

        if remote is False:
            return False
        try:
            with tempfile.TemporaryDirectory(
                prefix=f".{output_dir.name}-remote-variable-", dir=output_dir
            ) as temporary_dir:
                archive = Path(temporary_dir) / archive_name
                if not self._install_variable_archive(
                    archive,
                    expected_hash,
                    expected_paths,
                    output_dir,
                    config.locale_name,
                    self._download_url(locale, "variable"),
                ):
                    return False
                persisted_archive = output_dir / config.output.variable_archive_name
                if archive.is_file():
                    archive.replace(persisted_archive)
            logger.info("Downloaded CJK variable base: locale=%s", config.locale_name)
            return True
        except (OSError, ValueError) as error:
            logger.warning(
                "Downloaded CJK variable base is invalid: locale=%s, error=%s",
                config.locale_name,
                error,
            )
            return False
