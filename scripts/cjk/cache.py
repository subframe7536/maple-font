from __future__ import annotations

import re
import tempfile
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from zipfile import BadZipFile, ZipFile, ZipInfo

from scripts.cjk.config.parser import serialize_cjk_build_config
from scripts.font_ops.fonttools import load_font
from scripts.pipeline.cache import read_build_cache, write_build_cache
from scripts.utils.downloads import cached_download_path
from scripts.utils.files import atomic_output, newest_mtime
from scripts.utils.hashing import hash_directory, hash_file, hash_files, hash_json
from scripts.utils.version import tool_versions

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig

_SCRIPTS = Path(__file__).resolve().parents[1]
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
VARIABLE_NAME_PATTERN = re.compile(
    r"^MapleMono-(?P<locale>[A-Za-z0-9]+)(?P<italic>-Italic)?-VF\.ttf$"
)


def static_hash_path(config: CJKBuildConfig) -> Path:
    """Return the sidecar hash path for a generated static base."""
    return config.output.dir / config.output.static_hash


def variable_hash_path(config: CJKBuildConfig) -> Path:
    """Return the sidecar hash path for generated variable base fonts."""
    return config.output.dir / config.output.variable_hash


def _local_base_name(config: CJKBuildConfig) -> str:
    return config.output.dir.resolve().as_posix()


def read_local_base_config(config: CJKBuildConfig) -> str | None:
    bases = read_build_cache().get("cjk_bases")
    key = bases.get(_local_base_name(config)) if isinstance(bases, dict) else None
    return key if isinstance(key, str) else None


def base_code_mtime() -> int:
    return newest_mtime([_SCRIPTS / "cjk", _SCRIPTS / "font_ops"])


def base_config_key(config: CJKBuildConfig, source_path: Path) -> str:
    """Hash of the config that shapes locally built CJK variable and static bases."""
    if config.source.download:
        # resolve_cached_download returns the verified origin/digest/name path.
        source_identity = source_path.parent.name
    else:
        source_identity = hash_file(source_path)
    return hash_json(
        {
            "build": serialize_cjk_build_config(config),
            "source": source_identity,
            "tools": tool_versions("fonttools", "skia-pathops"),
            "naming": asdict(config.naming),
            "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
            "feature_font_path": str(config.feature_font_path),
        }
    )


def has_matching_local_base_config(config: CJKBuildConfig) -> bool:
    """True when locally built CJK base outputs match ``config``."""
    recorded = read_local_base_config(config)
    if recorded is None:
        return False
    try:
        source = config.source
        path = source.path
        if download := source.download:
            cached = cached_download_path(
                path, download.url, download.path_in_archive, download.sha256
            )
            if cached is None or hash_file(cached) != cached.parent.name:
                return False
            path = cached
        return recorded == base_config_key(config, path)
    except (OSError, ValueError):
        return False


def _update_local_base_config(config: CJKBuildConfig, key: str | None) -> None:
    record = read_build_cache()
    raw_bases = record.get("cjk_bases")
    bases = raw_bases if isinstance(raw_bases, dict) else {}
    name = _local_base_name(config)
    if key is None:
        if name not in bases:
            return
        del bases[name]
    else:
        bases[name] = key
    record["cjk_bases"] = bases
    write_build_cache(record)


def write_local_base_config(config: CJKBuildConfig, key: str) -> None:
    _update_local_base_config(config, key)


def clear_local_base_config(config: CJKBuildConfig) -> None:
    _update_local_base_config(config, None)


def published_digest(config: CJKBuildConfig, mode: str) -> str | None:
    path = static_hash_path(config) if mode == "static" else variable_hash_path(config)
    try:
        digest = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None
    return digest if HASH_PATTERN.fullmatch(digest) else None


def has_valid_variable_base(config: CJKBuildConfig) -> bool:
    digest = published_digest(config, "variable")
    if not digest:
        return False
    try:
        return hash_files({p.name: p for p in variable_paths(config)}) == digest
    except (OSError, ValueError):
        return False


def variable_paths(config: CJKBuildConfig) -> tuple[Path, Path]:
    """Return the regular and italic variable base paths in stable order."""
    return (
        config.output.dir / config.output.regular_variable,
        config.output.dir / config.output.italic_variable,
    )


def write_static_hash(config: CJKBuildConfig, static_dir: Path) -> None:
    """Write one directory digest for the complete static CJK stage."""
    digest = hash_directory(static_dir)
    with atomic_output(static_hash_path(config)) as temporary:
        temporary.write_text(f"{digest}\n", encoding="utf-8")


def write_variable_hash(config: CJKBuildConfig) -> None:
    """Write a digest covering only the regular and italic variable outputs."""
    paths = variable_paths(config)
    missing = [path for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "Variable CJK base output is missing: "
            + ", ".join(str(path) for path in missing)
        )
    digest = hash_files({path.name: path for path in paths})
    with atomic_output(variable_hash_path(config)) as temporary:
        temporary.write_text(f"{digest}\n", encoding="utf-8")


def _validate_root_level_ttf_members(
    members: list[ZipInfo], archive_label: str
) -> list[str]:
    """Validate archive member shape shared by static and variable bases."""
    names = [member.filename for member in members]
    if len(names) != len({name.lower() for name in names}):
        raise ValueError(f"{archive_label} archive contains duplicate members")
    for member in members:
        member_path = PurePosixPath(member.filename)
        if (
            member.is_dir()
            or "/" in member.filename
            or "\\" in member.filename
            or member.filename != member_path.name
            or member_path.name in {"", ".", ".."}
            or member_path.suffix.lower() != ".ttf"
        ):
            raise ValueError(
                f"{archive_label} archive must contain only root-level TTF files: "
                f"{member.filename!r}"
            )
    return names


class ArchiveDigestMismatch(ValueError):
    """A readable base archive belongs to a different content revision."""


def verify_static_archive(
    archive_path: Path,
    expected_hash_path: Path,
    extracted_dir: Path | None = None,
) -> None:
    """Verify a static archive against a committed directory hash."""
    expected_hash = expected_hash_path.read_text(encoding="utf-8").strip()
    if not HASH_PATTERN.fullmatch(expected_hash):
        raise ValueError(f"Invalid static hash: {expected_hash_path}")

    try:
        with ZipFile(archive_path) as archive:
            members = archive.infolist()
            if not members:
                raise ValueError(f"Static archive is empty: {archive_path}")
            _validate_root_level_ttf_members(members, "Static")
            if extracted_dir is None:
                with tempfile.TemporaryDirectory(
                    prefix="cjk-static-verify-"
                ) as extract_dir:
                    archive.extractall(extract_dir)
                    actual_hash = hash_directory(Path(extract_dir))
            else:
                actual_hash = hash_directory(extracted_dir)
    except BadZipFile as error:
        raise ValueError(f"Invalid static archive: {archive_path}") from error

    if actual_hash != expected_hash:
        raise ArchiveDigestMismatch(
            f"Static archive hash mismatch: expected {expected_hash}, got {actual_hash}"
        )


def _verify_variable_directory(names: list[str], extracted_dir: Path) -> str:
    """Validate variable fonts in an extracted archive and return their digest."""
    for name in names:
        font_path = extracted_dir / name
        try:
            font = load_font(font_path)
        except Exception as error:
            raise ValueError(
                f"Variable archive member is not a valid font: {name}"
            ) from error
        try:
            if "fvar" not in font:
                raise ValueError(f"Variable archive member is not variable: {name}")
        finally:
            font.close()
    return hash_directory(extracted_dir)


def verify_variable_archive(
    archive_path: Path,
    expected_hash_path: Path,
    expected_names: tuple[str, ...] | None = None,
    extracted_dir: Path | None = None,
) -> None:
    """Verify a variable base archive and its regular/italic font members."""
    expected_hash = expected_hash_path.read_text(encoding="utf-8").strip()
    if not HASH_PATTERN.fullmatch(expected_hash):
        raise ValueError(f"Invalid variable hash: {expected_hash_path}")

    try:
        with ZipFile(archive_path) as archive:
            members = archive.infolist()
            names = _validate_root_level_ttf_members(members, "Variable")
            if len(names) != 2:
                raise ValueError(
                    "Variable archive must contain exactly two TTF files: "
                    f"{archive_path}"
                )
            if expected_names is not None and set(names) != set(expected_names):
                raise ValueError(
                    "Variable archive members do not match the expected outputs: "
                    f"expected {sorted(expected_names)}, got {sorted(names)}"
                )
            if expected_names is None:
                parsed_names = [VARIABLE_NAME_PATTERN.fullmatch(name) for name in names]
                locales = {
                    match.group("locale") for match in parsed_names if match is not None
                }
                if (
                    any(match is None for match in parsed_names)
                    or len(locales) != 1
                    or sum(
                        match is not None and match.group("italic") is None
                        for match in parsed_names
                    )
                    != 1
                ):
                    raise ValueError(
                        "Variable archive members do not match the expected regular "
                        "and italic CJK variable font names"
                    )
            if extracted_dir is None:
                with tempfile.TemporaryDirectory(
                    prefix="cjk-variable-verify-"
                ) as extract_dir:
                    archive.extractall(extract_dir)
                    actual_hash = _verify_variable_directory(
                        names,
                        Path(extract_dir),
                    )
            else:
                actual_hash = _verify_variable_directory(names, extracted_dir)
    except BadZipFile as error:
        raise ValueError(f"Invalid variable archive: {archive_path}") from error

    if actual_hash != expected_hash:
        raise ArchiveDigestMismatch(
            f"Variable archive hash mismatch: expected {expected_hash}, got {actual_hash}"
        )


def has_valid_cjk_static_cache(
    config: CJKBuildConfig,
    static_dir: Path,
    required_styles: set[str],
) -> bool:
    """Validate required static styles and the stage-level directory digest."""
    if not static_dir.is_dir():
        return False

    prefix = f"{config.naming.static_file_prefix}-"
    available_styles = {
        path.stem.removeprefix(prefix)
        for path in static_dir.glob("*.ttf")
        if path.name.startswith(prefix)
    }
    if not required_styles.issubset(available_styles):
        return False

    hash_path = static_hash_path(config)
    if not hash_path.is_file():
        return False
    try:
        expected = hash_path.read_text(encoding="utf-8").strip()
        actual = hash_directory(static_dir)
    except Exception:
        return False
    return bool(expected) and expected == actual
