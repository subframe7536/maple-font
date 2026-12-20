from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

import py7zr

from scripts.utils.errors import ArchiveError, ArchiveMemberNotFoundError, DownloadError
from scripts.utils.hashing import hash_file
from scripts.utils.logging import log_progress, logger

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
        logger.info("Use GitHub mirror: url=%s", resolved_url)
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
    logger.info("Downloaded file: path=%s, bytes=%s", target_path, downloaded_size)


def _download_metadata_path(target: Path) -> Path:
    return target.with_name(f".{target.name}.download.json")


def _read_download_metadata(target: Path) -> dict[str, Any] | None:
    metadata_path = _download_metadata_path(target)
    try:
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _is_cached_download_valid(
    target: Path,
    *,
    url: str,
    path_in_archive: str | None,
    expected_sha256: str | None,
) -> bool:
    if not target.is_file():
        return False
    metadata = _read_download_metadata(target)
    if metadata is None:
        return False
    recorded_sha256 = metadata.get("sha256")
    if (
        metadata.get("url") != url
        or metadata.get("path_in_archive") != path_in_archive
        or not isinstance(recorded_sha256, str)
        or not recorded_sha256
    ):
        return False
    if expected_sha256 is not None and recorded_sha256 != expected_sha256:
        return False
    try:
        return hash_file(target) == recorded_sha256
    except OSError:
        return False


def _publish_managed_file(
    staged_path: Path,
    target: Path,
    *,
    name: str,
    url: str,
    path_in_archive: str | None,
    expected_sha256: str | None,
) -> None:
    actual_sha256 = hash_file(staged_path)
    if expected_sha256 is not None and actual_sha256 != expected_sha256:
        raise DownloadError(
            f"Checksum mismatch for {name}: expected {expected_sha256}, got {actual_sha256}"
        )
    metadata_path = _download_metadata_path(target)
    temp_meta = metadata_path.with_name(
        f".{metadata_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    payload = {
        "url": url,
        "path_in_archive": path_in_archive,
        "sha256": actual_sha256,
    }
    try:
        temp_meta.write_text(
            json.dumps(payload, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staged_path.replace(target)
        temp_meta.replace(metadata_path)
    except BaseException:
        temp_meta.unlink(missing_ok=True)
        raise


def resolve_cached_download(
    name: str,
    target_path: str | Path,
    url: str | None,
    github_mirror: str = GITHUB_HOST,
    *,
    path_in_archive: str | None = None,
    expected_sha256: str | None = None,
) -> Path:
    """Return a cached file or atomically populate it from a file or 7z URL."""
    target = Path(target_path)
    if not url:
        if not target.is_file():
            raise FileNotFoundError(f"{name} not found: {target}")
        if expected_sha256 is not None:
            actual_sha256 = hash_file(target)
            if actual_sha256 != expected_sha256:
                raise DownloadError(
                    f"Checksum mismatch for {name}: expected {expected_sha256}, got {actual_sha256}"
                )
        return target

    if _is_cached_download_valid(
        target,
        url=url,
        path_in_archive=path_in_archive,
        expected_sha256=expected_sha256,
    ):
        return target

    temporary_path = _temporary_download_path(target)
    is_archive = False
    try:
        _download_to_temporary(name, url, temporary_path, github_mirror)
        is_archive = py7zr.is_7zfile(temporary_path)
        if is_archive:
            _extract_7z_member(
                temporary_path,
                target,
                path_in_archive,
                name=name,
                url=url,
                expected_sha256=expected_sha256,
            )
        else:
            _publish_plain_download(
                temporary_path,
                target,
                path_in_archive,
                name=name,
                url=url,
                expected_sha256=expected_sha256,
            )
    except (DownloadError, ArchiveError):
        temporary_path.unlink(missing_ok=True)
        raise
    except Exception as error:
        temporary_path.unlink(missing_ok=True)
        if is_archive:
            raise ArchiveError(
                f"Failed to extract {name} to {target}: {error}"
            ) from error
        raise DownloadError(
            f"Failed to finalize {name} at {target}: {error}"
        ) from error
    temporary_path.unlink(missing_ok=True)
    return target


def _temporary_download_path(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    return target.with_name(
        f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.download"
    )


def _download_to_temporary(
    name: str, url: str, temporary_path: Path, github_mirror: str
) -> None:
    try:
        download_file(url, temporary_path, github_mirror)
    except Exception as error:
        raise DownloadError(f"Failed to download {name} from {url}: {error}") from error


def _extract_7z_member(
    archive_path: Path,
    target: Path,
    path_in_archive: str | None,
    *,
    name: str,
    url: str,
    expected_sha256: str | None = None,
) -> None:
    if path_in_archive is None:
        raise ArchiveError("download.path_in_archive is required for a 7z archive")
    member_path = validate_archive_path(path_in_archive)
    with tempfile.TemporaryDirectory(
        prefix=f".{target.name}.extract-", dir=target.parent
    ) as extract_tmp:
        extract_dir = Path(extract_tmp)
        with py7zr.SevenZipFile(archive_path, mode="r") as archive:
            _select_7z_member(archive.list(), member_path)
            archive.extract(path=extract_dir, targets=[member_path])
        extracted_path = extract_dir.joinpath(*member_path.split("/"))
        if not extracted_path.is_file():
            raise ArchiveError(
                f"extracted archive member is not a file: {member_path!r}"
            )
        if extracted_path.stat().st_size > MAX_EXTRACTED_BYTES:
            raise ArchiveError(
                f"Selected 7z member exceeds extracted size limit: {member_path!r}"
            )
        _publish_managed_file(
            extracted_path,
            target,
            name=name,
            url=url,
            path_in_archive=member_path,
            expected_sha256=expected_sha256,
        )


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


def _publish_plain_download(
    temporary_path: Path,
    target: Path,
    path_in_archive: str | None,
    *,
    name: str,
    url: str,
    expected_sha256: str | None = None,
) -> None:
    if path_in_archive is not None:
        raise ArchiveError("download.path_in_archive is only valid for a 7z archive")
    _publish_managed_file(
        temporary_path,
        target,
        name=name,
        url=url,
        path_in_archive=None,
        expected_sha256=expected_sha256,
    )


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
) -> bool:
    archive_path = Path(zip_path)
    metadata_path = _download_metadata_path(archive_path)
    if url is None:
        if not archive_path.is_file():
            return False
        try:
            if expected_sha256 is not None:
                actual_sha256 = hash_file(archive_path)
                if actual_sha256 != expected_sha256:
                    raise ValueError(
                        f"Archive checksum mismatch: expected {expected_sha256}, got {actual_sha256}"
                    )
            with ZipFile(archive_path, "r") as zip_file:
                _validate_zip_resources(zip_file)
        except Exception:
            if preserve_archive:
                logger.warning("Invalid local archive: path=%s", archive_path)
                return False
            logger.warning("Remove invalid cached archive: path=%s", archive_path)
            archive_path.unlink(missing_ok=True)
            metadata_path.unlink(missing_ok=True)
            return False
    else:
        reuse_cached = False
        if _is_cached_download_valid(
            archive_path,
            url=url,
            path_in_archive=None,
            expected_sha256=expected_sha256,
        ):
            try:
                with ZipFile(archive_path, "r") as zip_file:
                    _validate_zip_resources(zip_file)
                reuse_cached = True
            except Exception:
                if preserve_archive:
                    logger.warning("Invalid local archive: path=%s", archive_path)
                    return False
                logger.warning("Remove invalid cached archive: path=%s", archive_path)
                archive_path.unlink(missing_ok=True)
                metadata_path.unlink(missing_ok=True)

        if not reuse_cached:
            logger.info("Download archive: name=%s, url=%s", name, url)
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_archive = archive_path.with_name(
                f".{archive_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.download"
            )
            try:
                download_file(url, temporary_archive, github_mirror)
                with ZipFile(temporary_archive, "r") as zip_file:
                    _validate_zip_resources(zip_file)
                _publish_managed_file(
                    temporary_archive,
                    archive_path,
                    name=name,
                    url=url,
                    path_in_archive=None,
                    expected_sha256=expected_sha256,
                )
            except Exception as error:
                temporary_archive.unlink(missing_ok=True)
                logger.error(
                    "Failed to download archive: name=%s, url=%s, error=%s",
                    name,
                    url,
                    error,
                )
                return False

    output_path = Path(output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{output_path.name}.extract-",
            dir=output_path.parent,
        ) as temporary_dir:
            temporary_output = Path(temporary_dir) / "files"
            temporary_output.mkdir()
            with ZipFile(archive_path, "r") as zip_file:
                _validate_zip_resources(zip_file)
                for member in zip_file.infolist():
                    if "\\" in member.filename or ":" in member.filename:
                        raise ValueError(
                            f"archive member uses invalid path syntax: {member.filename}"
                        )
                    member_path = PurePosixPath(member.filename)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise ValueError(
                            f"archive member escapes extraction root: {member.filename}"
                        )
                zip_file.extractall(temporary_output)
            if output_path.exists():
                backup_dir = Path(temporary_dir) / "backup"
                output_path.replace(backup_dir)
                try:
                    temporary_output.replace(output_path)
                except BaseException:
                    backup_dir.replace(output_path)
                    raise
            else:
                temporary_output.replace(output_path)
            output_path.chmod(0o755)
        if remove_zip:
            archive_path.unlink(missing_ok=True)
            metadata_path.unlink(missing_ok=True)
        return True
    except (BadZipFile, ValueError) as error:
        if url is not None and not preserve_archive:
            archive_path.unlink(missing_ok=True)
            metadata_path.unlink(missing_ok=True)
        logger.error("Failed to extract archive: name=%s, error=%s", name, error)
        return False
    except Exception as error:
        logger.error("Failed to extract archive: name=%s, error=%s", name, error)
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
        logger.info("Remove mismatched FontPatcher version: path=%s", target_path)
        shutil.rmtree(target_path, ignore_errors=True)

    zip_path = Path(f"FontPatcher-{version}.zip")
    url = (
        "https://github.com/ryanoasis/nerd-fonts/releases/"
        f"download/v{version}/FontPatcher.zip"
    )
    if not download_zip_and_extract(
        name="Nerd Font Patcher",
        url=url,
        zip_path=zip_path,
        output_dir=target_path,
        github_mirror=github_mirror,
    ):
        return False

    if patcher_path.is_file() and f"# Nerd Fonts Version: {version}" in (
        patcher_path.read_text(encoding="utf-8")
    ):
        return True

    zip_path.unlink(missing_ok=True)
    _download_metadata_path(zip_path).unlink(missing_ok=True)
    logger.error("FontPatcher version mismatch: version=%s, url=%s", version, url)
    return False
