from __future__ import annotations

import json
import shutil
import stat
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from os import environ, getpid, scandir
from os import stat as os_stat
from pathlib import Path
from threading import get_ident
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.utils.hashing import hash_file
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable

SOURCE_DATE_EPOCH = "SOURCE_DATE_EPOCH"
ZIP_MIN_EPOCH = 315_532_800
ZIP_MAX_EPOCH = 4_354_819_198
ZIP_FILE_MODE = stat.S_IFREG | 0o644
TEMP_DIR = Path("fonts/.cache/temp")


def join_path(*parts: str | Path) -> str:
    if not parts:
        raise ValueError("At least one path part is required")
    result = Path(parts[0])
    for part in parts[1:]:
        result /= part
    return str(result)


_SKIP_DIRS = frozenset({"__pycache__", "tests", "tests_e2e"})


def newest_mtime(paths: Iterable[Path]) -> int:
    """Latest modification time (ns) under the given files and directories."""
    latest = 0
    pending_dirs: list[str] = []
    for path in paths:
        try:
            info = os_stat(path)
        except FileNotFoundError:
            continue
        latest = max(latest, info.st_mtime_ns)
        if stat.S_ISDIR(info.st_mode):
            pending_dirs.append(str(path))
    while pending_dirs:
        with scandir(pending_dirs.pop()) as entries:
            for entry in entries:
                if entry.name in _SKIP_DIRS:
                    continue
                try:
                    info = entry.stat()
                except FileNotFoundError:
                    continue
                latest = max(latest, info.st_mtime_ns)
                if stat.S_ISDIR(info.st_mode):
                    pending_dirs.append(entry.path)
    return latest


def is_fresh(
    files: Iterable[Path],
    inputs: Iterable[Path],
    since: int = 0,
    inputs_mtime: int | None = None,
) -> bool:
    """True when every file exists, has content and is newer than all inputs.

    ``since`` is an extra modification time (ns) the files must not predate.
    """
    oldest: int | None = None
    for path in files:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            return False
        oldest = info.st_mtime_ns if oldest is None else min(oldest, info.st_mtime_ns)
    input_paths = list(inputs)
    if any(not path.exists() for path in input_paths):
        return False
    latest_input = newest_mtime(input_paths) if inputs_mtime is None else inputs_mtime
    return oldest is not None and oldest >= max(latest_input, since)


def replace_with_retry(source: Path, target: Path) -> None:
    """Retry atomic replacement while Windows temporarily holds a file handle."""
    for delay in (0.01, 0.02, 0.04, 0.08, 0.16, 0.32):
        try:
            source.replace(target)
            return
        except OSError as error:
            # Access denied, sharing violation, or lock violation.
            if getattr(error, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)
    source.replace(target)


def _match_existing_name_case(path: Path) -> None:
    """Rename an existing file whose name differs from ``path`` only by case.

    Replacing a file on a case-insensitive filesystem can keep its old name.
    """
    if not path.is_file():
        return
    names = [entry.name for entry in path.parent.iterdir()]
    if path.name in names:
        return
    for name in names:
        if name.casefold() == path.name.casefold():
            replace_with_retry(path.with_name(name), path)
            return


@contextmanager
def staging_dir(path: Path) -> Generator[Path]:
    """Create an ordinary staging directory at ``path`` and remove it on exit."""
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@contextmanager
def atomic_output(path: Path) -> Generator[Path]:
    """Publish a completed sibling file without replacing the old one on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{getpid()}.{get_ident()}.tmp")
    try:
        yield temporary
        _match_existing_name_case(path)
        replace_with_retry(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(
    file_path: str | Path,
    data: Any,
    indent: int = 2,
    sort_keys: bool = False,
    atomic: bool = False,
) -> None:
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if atomic:
        with (
            atomic_output(path) as temporary,
            temporary.open("w", encoding="utf-8", newline="\n") as file,
        ):
            json.dump(data, file, indent=indent, sort_keys=sort_keys)
    else:
        with path.open("w", encoding="utf-8", newline="\n") as file:
            json.dump(data, file, indent=indent, sort_keys=sort_keys)


def _archive_timestamp() -> tuple[int, int, int, int, int, int]:
    raw_value = environ.get(SOURCE_DATE_EPOCH)
    if raw_value is None:
        epoch = ZIP_MIN_EPOCH
    else:
        try:
            epoch = int(raw_value)
        except ValueError as error:
            raise ValueError(f"{SOURCE_DATE_EPOCH} must be an integer") from error
        if epoch < 0:
            raise ValueError(f"{SOURCE_DATE_EPOCH} must not be negative")
        epoch = min(max(epoch, ZIP_MIN_EPOCH), ZIP_MAX_EPOCH)
    value = datetime.fromtimestamp(epoch, UTC)
    return (value.year, value.month, value.day, value.hour, value.minute, value.second)


def _archive_info(
    archive_path: str,
    timestamp: tuple[int, int, int, int, int, int],
    compression: int,
) -> ZipInfo:
    info = ZipInfo(archive_path, timestamp)
    info.compress_type = compression
    info.create_system = 3
    info.external_attr = ZIP_FILE_MODE << 16
    return info


def _write_archive_file(
    archive: ZipFile,
    source: Path,
    archive_path: str,
    timestamp: tuple[int, int, int, int, int, int],
    compression: int,
) -> None:
    info = _archive_info(archive_path, timestamp, compression)
    with (
        source.open("rb") as input_file,
        archive.open(
            info,
            "w",
            force_zip64=True,
        ) as output_file,
    ):
        shutil.copyfileobj(input_file, output_file, length=1024 * 1024)


def _write_archive_text(
    archive: ZipFile,
    content: str,
    archive_path: str,
    timestamp: tuple[int, int, int, int, int, int],
    compression: int,
) -> None:
    archive.writestr(
        _archive_info(archive_path, timestamp, compression),
        content.encode("utf-8"),
    )


def archive(
    source: str | Path,
    target: str | Path,
    include: Callable[[str], bool],
) -> None:
    source_path = Path(source)
    if not source_path.is_dir():
        raise NotADirectoryError(f"Invalid archive source directory: {source_path}")
    target_path = Path(target)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = target_path.with_name(
        f".{target_path.name}.{getpid()}.{get_ident()}.tmp"
    )
    timestamp = _archive_timestamp()
    try:
        with ZipFile(
            temporary_path, "w", compression=ZIP_BZIP2, compresslevel=9
        ) as zip_file:
            for child in sorted(source_path.iterdir()):
                if child.is_file() and include(str(child)):
                    _write_archive_file(
                        zip_file,
                        child,
                        child.name,
                        timestamp,
                        ZIP_BZIP2,
                    )
        temporary_path.replace(target_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    logger.info("Created archive: path=%s", target)


def archive_fonts(
    source_file_or_dir_path: str | Path,
    target_parent_dir_path: str,
    family_name_compact: str,
    suffix: str,
    build_config_path: str,
    files: list[Path] | None = None,
    compute_hash: bool = True,
) -> tuple[str, str]:
    source_path = Path(source_file_or_dir_path)
    if not source_path.is_dir():
        raise NotADirectoryError(f"Invalid archive source directory: {source_path}")
    source_folder_name = source_path.name
    archive_label = archive_output_label(source_folder_name)
    zip_name_without_ext = f"{family_name_compact}-{archive_label}{suffix}"
    zip_path = join_path(target_parent_dir_path, f"{zip_name_without_ext}.zip")
    timestamp = _archive_timestamp()

    source_files = {
        file_path.relative_to(source_path).as_posix(): file_path
        for file_path in (files if files is not None else source_path.rglob("*"))
        if file_path.is_file()
    }
    source_files.pop("README.md", None)
    font_files = [
        relative_path
        for relative_path, file_path in source_files.items()
        if file_path.suffix.lower() in {".otf", ".ttf", ".woff2"}
    ]
    source_files["LICENSE.txt"] = Path("OFL.txt")
    if not source_folder_name.startswith("Variable"):
        source_files["config.json"] = Path(build_config_path)
    generated_text = {
        "README.md": archive_font_readme(zip_name_without_ext, font_files),
    }

    zip_target = Path(zip_path)
    zip_target.parent.mkdir(parents=True, exist_ok=True)
    temporary_zip = zip_target.with_name(
        f".{zip_target.name}.{getpid()}.{get_ident()}.tmp"
    )
    try:
        with ZipFile(
            temporary_zip, "w", compression=ZIP_DEFLATED, compresslevel=5
        ) as zip_file:
            for archive_path in sorted(source_files.keys() | generated_text.keys()):
                if archive_path in generated_text:
                    _write_archive_text(
                        zip_file,
                        generated_text[archive_path],
                        archive_path,
                        timestamp,
                        ZIP_DEFLATED,
                    )
                    continue
                _write_archive_file(
                    zip_file,
                    source_files[archive_path],
                    archive_path,
                    timestamp,
                    ZIP_DEFLATED,
                )
        temporary_zip.replace(zip_target)
    except BaseException:
        temporary_zip.unlink(missing_ok=True)
        raise

    return (hash_file(zip_target) if compute_hash else ""), zip_name_without_ext


def archive_output_label(source_folder_name: str) -> str:
    if source_folder_name == "Variable":
        return "VF"
    if source_folder_name.startswith("Variable-"):
        return f"{source_folder_name.removeprefix('Variable-')}-VF"
    return source_folder_name


def archive_font_readme(archive_name: str, font_files: list[str]) -> str:
    lines = [f"# {archive_name}", "", "## Font Files", ""]
    lines.extend(
        f"- [{font_file}](./{quote(font_file, safe='/')})"
        for font_file in sorted(font_files)
    )
    return "\n".join(lines) + "\n"
