from __future__ import annotations

import json
import os
import re
import shutil
import stat
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

import py7zr

from scripts.utils.errors import ArchiveError, ArchiveMemberNotFoundError, DownloadError
from scripts.utils.files import TEMP_DIR, staging_dir
from scripts.utils.hashing import hash_file, hash_json
from scripts.utils.logging import build_log

if TYPE_CHECKING:
    from collections.abc import Callable


GITHUB_HOST = "github.com"
GITHUB_RAW_HOST = "raw.githubusercontent.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
DOWNLOAD_TIMEOUT_SECONDS = 60
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 10_000


def github_host(default: str = GITHUB_HOST) -> str:
    configured = os.environ.get("GITHUB", default).strip().rstrip("/")
    return configured or GITHUB_HOST


def github_mirror_from_config(config_path: str | Path = "config.json") -> str:
    """Return the task download mirror, with GITHUB taking precedence."""
    data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    configured = data.get("github_mirror", GITHUB_HOST)
    if not isinstance(configured, str):
        raise ValueError("github_mirror must be a string")
    return github_host(configured)


def resolve_download_url(url: str, github_mirror: str = GITHUB_HOST) -> str:
    """Resolve GitHub release and raw URLs through the configured mirror host."""
    mirror = github_host(github_mirror)
    parsed = urlsplit(url)
    host = parsed.hostname
    if (
        mirror != GITHUB_HOST
        and host in {GITHUB_HOST, GITHUB_RAW_HOST, "api.github.com"}
        and "{url}" in mirror
    ):
        return mirror.replace("{url}", url)
    if host == GITHUB_RAW_HOST:
        path_parts = parsed.path.lstrip("/").split("/", 2)
        if len(path_parts) == 3:
            owner, repository, remainder = path_parts
            parsed = parsed._replace(
                scheme="https",
                netloc=GITHUB_HOST,
                path=f"/{owner}/{repository}/raw/{remainder}",
            )
            host = GITHUB_HOST
    if mirror == GITHUB_HOST:
        return urlunsplit(parsed)
    mirror_url = mirror if "://" in mirror else f"https://{mirror}"
    parsed_mirror = urlsplit(mirror_url)

    def mirrored_url(path: str) -> str:
        mirror_path = f"{parsed_mirror.path.rstrip('/')}/{path.lstrip('/')}"
        return urlunsplit(
            (
                parsed_mirror.scheme or "https",
                parsed_mirror.netloc,
                mirror_path,
                parsed.query,
                parsed.fragment,
            )
        )

    if host == GITHUB_HOST:
        return mirrored_url(parsed.path)
    return url


def _download_request(url: str, github_mirror: str) -> Request:
    resolved_url = resolve_download_url(url, github_mirror)
    if resolved_url != url:
        build_log.info("Use GitHub mirror: url=%s", resolved_url)
    return Request(resolved_url, headers={"User-Agent": USER_AGENT})


def download_json(
    url: str,
    github_mirror: str = GITHUB_HOST,
) -> dict[str, Any]:
    """Download a JSON object after resolving its GitHub mirror URL."""
    with urlopen(
        _download_request(url, github_mirror),
        timeout=DOWNLOAD_TIMEOUT_SECONDS,
    ) as response:
        payload = response.read(MAX_JSON_BYTES + 1)
    if len(payload) > MAX_JSON_BYTES:
        raise ValueError(
            f"JSON download exceeds limit of {_format_size(MAX_JSON_BYTES)}: {url}"
        )
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError(f"Downloaded JSON must be an object: {url}")
    return data


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{size} B"
        value /= 1024
    raise AssertionError("unreachable")


def log_progress(message: str, *, complete: bool = False) -> None:
    """Refresh download progress in place on the project log stream."""
    build_log.info(message, extra={"progress_complete": complete})


def _download_progress_message(
    target_path: str | Path,
    downloaded_size: int,
    total_size: int,
) -> str:
    percentage = min(downloaded_size * 100 // total_size, 100)
    return (
        f"Downloading {Path(target_path).name}: {percentage:3d}% "
        f"({_format_size(downloaded_size)} / {_format_size(total_size)})"
    )


def download_file(
    url: str,
    target_path: str | Path,
    github_mirror: str = GITHUB_HOST,
) -> None:
    request = _download_request(url, github_mirror)
    with (
        urlopen(
            request,
            timeout=DOWNLOAD_TIMEOUT_SECONDS,
        ) as response,
        Path(target_path).open("wb") as output,
    ):
        downloaded_size = 0
        try:
            total_size = int(response.headers.get("Content-Length", 0))
        except (TypeError, ValueError):
            total_size = 0
        if total_size < 0:
            raise OSError(f"Invalid negative Content-Length: {total_size}")
        if total_size > MAX_DOWNLOAD_BYTES:
            raise OSError(
                "Declared download size exceeds limit: "
                f"{_format_size(total_size)} > {_format_size(MAX_DOWNLOAD_BYTES)}"
            )
        last_percentage = -1
        progress_message: str | None = None
        if total_size > 0:
            progress_message = _download_progress_message(target_path, 0, total_size)
            log_progress(progress_message)
            last_percentage = 0
        try:
            while chunk := response.read(65536):
                downloaded_size += len(chunk)
                if downloaded_size > MAX_DOWNLOAD_BYTES:
                    raise OSError(
                        "Downloaded file exceeds limit of "
                        f"{_format_size(MAX_DOWNLOAD_BYTES)}"
                    )
                output.write(chunk)
                if total_size <= 0:
                    continue
                percentage = min(downloaded_size * 100 // total_size, 100)
                if percentage == last_percentage or percentage == 100:
                    continue
                last_percentage = percentage
                progress_message = _download_progress_message(
                    target_path,
                    downloaded_size,
                    total_size,
                )
                log_progress(progress_message)
            if total_size > 0 and downloaded_size != total_size:
                raise OSError(
                    "Downloaded file size does not match Content-Length: "
                    f"expected {total_size} bytes, received {downloaded_size} bytes"
                )
        finally:
            if total_size > 0:
                progress_message = _download_progress_message(
                    target_path,
                    downloaded_size,
                    total_size,
                )
                log_progress(progress_message, complete=True)
    build_log.info("Downloaded file: path=%s, bytes=%s", target_path, downloaded_size)


def _origin_directory(target: Path, url: str, member: str | None) -> Path:
    return target.parent / ".maple-downloads" / hash_json([target.name, url, member])


def cached_download_path(
    target: Path, url: str, member: str | None, expected_sha256: str | None
) -> Path | None:
    """Locate the immutable bytes for this download without fetching anything."""
    origin = _origin_directory(target, url, member)
    digest = expected_sha256
    if digest is None:
        try:
            digest = (origin / "current").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return None
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        return None
    return origin / digest.lower() / target.name


def _check_digest(name: str, path: Path, expected: str | None) -> str:
    digest = hash_file(path)
    if expected is not None and digest != expected.lower():
        raise DownloadError(
            f"Checksum mismatch for {name}: expected {expected}, got {digest}"
        )
    return digest


def resolve_cached_download(
    name: str,
    target_path: str | Path,
    url: str | None,
    github_mirror: str = GITHUB_HOST,
    *,
    path_in_archive: str | None = None,
    expected_sha256: str | None = None,
    validate: Callable[[Path], None] | None = None,
) -> Path:
    """Return the manual input or a verified, content-addressed download."""
    target = Path(target_path)
    if not url:
        if not target.is_file():
            raise FileNotFoundError(f"{name} not found: {target}")
        if expected_sha256 is not None:
            _check_digest(name, target, expected_sha256)
        if validate:
            validate(target)
        return target

    origin = _origin_directory(target, url, path_in_archive)
    cached = cached_download_path(target, url, path_in_archive, expected_sha256)
    if (
        cached is not None
        and cached.is_file()
        and not cached.is_symlink()
        and hash_file(cached) == cached.parent.name
    ):
        try:
            if validate:
                validate(cached)
            return cached
        except Exception:
            # A release asset may have been replaced at the same URL.
            build_log.info(
                "Cached download failed validation; refresh it: name=%s, url=%s",
                name,
                url,
            )

    origin.mkdir(parents=True, exist_ok=True)
    with staging_dir(TEMP_DIR / "downloads" / "resolve") as staging:
        staged = staging / "payload"
        # Never attribute a legacy file to a URL on structure alone. A matching
        # pin is sufficient proof; hash the private copy, not a reopenable path.
        adopted = False
        if expected_sha256 is not None and target.is_file():
            shutil.copyfile(target, staged)
            adopted = hash_file(staged) == expected_sha256.lower()
        if not adopted:
            try:
                download_file(url, staged, github_mirror)
            except Exception as error:
                raise DownloadError(
                    f"Failed to download {name} from {url}: {error}"
                ) from error
            if py7zr.is_7zfile(staged):
                staged = _extract_7z_member(
                    staged, staging / "extracted", path_in_archive
                )
            elif path_in_archive is not None:
                raise ArchiveError(
                    "download.path_in_archive is only valid for a 7z archive"
                )
        digest = _check_digest(name, staged, expected_sha256)
        if validate:
            validate(staged)
        blob = origin / digest / target.name
        blob.parent.mkdir(exist_ok=True)
        if not (blob.is_file() and not blob.is_symlink() and hash_file(blob) == digest):
            try:
                staged.replace(blob)
            except PermissionError:
                if not (
                    blob.is_file()
                    and not blob.is_symlink()
                    and hash_file(blob) == digest
                ):
                    raise
        # Publish the pointer only after its immutable payload exists. A
        # concurrent refresh can change the pointer but not our returned bytes.
        pointer = staging / "current"
        pointer.write_text(digest, encoding="ascii")
        pointer.replace(origin / "current")
        return blob


def _extract_7z_member(
    archive_path: Path, directory: Path, path_in_archive: str | None
) -> Path:
    if path_in_archive is None:
        raise ArchiveError("download.path_in_archive is required for a 7z archive")
    member_path = validate_archive_path(path_in_archive)
    try:
        with py7zr.SevenZipFile(archive_path, mode="r") as archive:
            _select_7z_member(archive.list(), member_path)
            archive.extract(path=directory, targets=[member_path])
    except ArchiveError:
        raise
    except Exception as error:
        raise ArchiveError(f"Failed to extract {member_path}: {error}") from error
    extracted = directory.joinpath(*member_path.split("/"))
    if (
        extracted.is_symlink()
        or not extracted.is_file()
        or extracted.stat().st_size > MAX_EXTRACTED_BYTES
    ):
        raise ArchiveError(f"Invalid extracted archive member: {member_path!r}")
    return extracted


def _select_7z_member(members: list[Any], member_path: str) -> Any:
    if len(members) > MAX_ARCHIVE_MEMBERS:
        raise ArchiveError(
            f"7z archive exceeds member limit: {len(members)} > {MAX_ARCHIVE_MEMBERS}"
        )
    matches = [member for member in members if member.filename == member_path]
    if len(matches) != 1:
        raise ArchiveMemberNotFoundError(
            "download.path_in_archive must match exactly one archive member: "
            f"{member_path!r} matched {len(matches)}"
        )
    member = matches[0]
    if not member.is_file or member.is_symlink:
        raise ArchiveError(
            f"download.path_in_archive must select a regular file: {member_path!r}"
        )
    extracted_size = member.uncompressed
    if (
        not isinstance(extracted_size, int)
        or extracted_size < 0
        or extracted_size > MAX_EXTRACTED_BYTES
    ):
        raise ArchiveError(
            f"Selected 7z member exceeds extracted size limit: {member_path!r}"
        )
    return member


def validate_archive_path(value: str) -> str:
    """Validate a slash-separated file path relative to an archive root."""
    if not value or value != value.strip():
        raise ValueError("must be a non-empty path without surrounding whitespace")
    if "\\" in value:
        raise ValueError("must use '/' as the path separator")
    if value.startswith("/") or PureWindowsPath(value).drive:
        raise ValueError("must be relative to the archive root")
    if any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("must not contain empty, '.' or '..' path segments")
    return value


def _validate_zip_resources(zip_file: ZipFile) -> None:
    members = zip_file.infolist()
    if len(members) > MAX_ARCHIVE_MEMBERS:
        raise ValueError(
            f"ZIP archive exceeds member limit: {len(members)} > {MAX_ARCHIVE_MEMBERS}"
        )
    extracted_size = sum(member.file_size for member in members)
    if extracted_size > MAX_EXTRACTED_BYTES:
        raise ValueError(
            "ZIP archive exceeds extracted size limit: "
            f"{_format_size(extracted_size)} > "
            f"{_format_size(MAX_EXTRACTED_BYTES)}"
        )

    for member in members:
        if stat.S_ISLNK(member.external_attr >> 16):
            raise ValueError(f"archive member cannot be a symlink: {member.filename}")
        if "\\" in member.filename or ":" in member.filename:
            raise ValueError(
                f"archive member uses invalid path syntax: {member.filename}"
            )
        member_path = PurePosixPath(member.filename)
        if (
            not member_path.parts
            or member_path.is_absolute()
            or any(part in {".", ".."} for part in member_path.parts)
        ):
            raise ValueError(
                f"archive member escapes extraction root: {member.filename}"
            )


def _extract_zip_safely(archive: ZipFile, destination: Path) -> None:
    total_bytes = 0
    chunk_size = 65536
    dest_root = destination.resolve()
    for member in archive.infolist():
        target_path = (destination / member.filename).resolve()
        if target_path != dest_root and dest_root not in target_path.parents:
            raise ValueError(
                f"archive member escapes extraction root: {member.filename}"
            )
        if member.is_dir():
            target_path.mkdir(parents=True, exist_ok=True)
            continue
        if dest_root not in target_path.parents:
            raise ValueError(
                f"archive member escapes extraction root: {member.filename}"
            )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(member, "r") as src, target_path.open("wb") as dst:
            while chunk := src.read(chunk_size):
                total_bytes += len(chunk)
                if total_bytes > MAX_EXTRACTED_BYTES:
                    raise ValueError(
                        "ZIP archive exceeds extracted size limit: "
                        f"{_format_size(total_bytes)} > "
                        f"{_format_size(MAX_EXTRACTED_BYTES)}"
                    )
                dst.write(chunk)


def download_zip_and_extract(
    name: str,
    url: str | None,
    zip_path: str | Path,
    output_dir: str | Path,
    remove_zip: bool = False,
    github_mirror: str = GITHUB_HOST,
    *,
    preserve_archive: bool = False,
    expected_sha256: str | None = None,
    validate_output: Callable[[Path, Path], None] | None = None,
) -> bool:
    target = Path(zip_path)
    output_path = Path(output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with staging_dir(
            TEMP_DIR / "downloads" / f"{output_path.name}-extract"
        ) as temporary_dir:
            temporary_output = temporary_dir / "files"

            def extract(path: Path) -> None:
                # A retry must not inherit files from a rejected cached archive.
                shutil.rmtree(temporary_output, ignore_errors=True)
                temporary_output.mkdir()
                with ZipFile(path) as archive:
                    _validate_zip_resources(archive)
                    _extract_zip_safely(archive, temporary_output)
                if validate_output is not None:
                    validate_output(temporary_output, path)

            # Extraction verifies member CRCs before a new cache entry is published.
            try:
                archive_path = resolve_cached_download(
                    name,
                    target,
                    url,
                    github_mirror,
                    expected_sha256=expected_sha256,
                    validate=extract,
                )
            except Exception:
                if url is None and not preserve_archive:
                    target.unlink(missing_ok=True)
                raise
            if output_path.exists() or output_path.is_symlink():
                backup_dir = temporary_dir / "backup"
                output_path.replace(backup_dir)
                try:
                    temporary_output.replace(output_path)
                except BaseException:
                    backup_dir.replace(output_path)
                    raise
            else:
                temporary_output.replace(output_path)
            output_path.chmod(0o755)
            if url is not None and not remove_zip:
                # The ZIP may also be a requested output. Extract from the
                # resolved object above, never from this mutable export path.
                with staging_dir(
                    TEMP_DIR / "downloads" / f"{target.name}-export"
                ) as export_tmp:
                    copy = export_tmp / "archive"
                    shutil.copyfile(archive_path, copy)
                    copy.replace(target)
        if remove_zip:
            target.unlink(missing_ok=True)
        return True
    except Exception as error:
        build_log.error("Failed to extract archive: name=%s, error=%s", name, error)
        return False


def check_font_patcher(
    version: str,
    github_mirror: str = GITHUB_HOST,
    target_dir: str | Path = "FontPatcher",
) -> bool:
    target_path = Path(target_dir)
    patcher_path = target_path / "font-patcher"
    if target_path.exists():
        if patcher_path.is_file() and f"# Nerd Fonts Version: {version}" in (
            patcher_path.read_text(encoding="utf-8")
        ):
            return True
        build_log.info("Remove mismatched FontPatcher version: path=%s", target_path)
        shutil.rmtree(target_path, ignore_errors=True)

    zip_path = target_path.parent / f"FontPatcher-{version}.zip"
    url = (
        "https://github.com/ryanoasis/nerd-fonts/releases/"
        f"download/v{version}/FontPatcher.zip"
    )

    def validate_patcher(extracted_dir: Path, _archive_path: Path) -> None:
        candidate = extracted_dir / "font-patcher"
        if not candidate.is_file() or f"# Nerd Fonts Version: {version}" not in (
            candidate.read_text(encoding="utf-8")
        ):
            raise ValueError(
                f"FontPatcher version mismatch: expected {version} from {url}"
            )

    if not download_zip_and_extract(
        name="Nerd Font Patcher",
        url=url,
        zip_path=zip_path,
        output_dir=target_path,
        github_mirror=github_mirror,
        validate_output=validate_patcher,
    ):
        return False

    return patcher_path.is_file() and f"# Nerd Fonts Version: {version}" in (
        patcher_path.read_text(encoding="utf-8")
    )
