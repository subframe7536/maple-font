"""Published CJK base archive validation and digest helpers."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from zipfile import BadZipFile, ZipFile, ZipInfo

from scripts.font_ops.fonttools import load_font
from scripts.utils.files import TEMP_DIR, atomic_output, staging_dir
from scripts.utils.hashing import hash_directory, hash_files

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig

HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
VARIABLE_NAME_PATTERN = re.compile(
    r"^MapleMono-(?P<locale>[A-Za-z0-9]+)(?P<italic>-Italic)?-VF\.ttf$"
)


def static_hash_path(config: CJKBuildConfig) -> Path:
    """Return the digest file path for a published static base."""
    return config.output.dir / config.output.static_hash


def variable_hash_path(config: CJKBuildConfig) -> Path:
    """Return the digest file path for published variable base fonts."""
    return config.output.dir / config.output.variable_hash


def variable_paths(config: CJKBuildConfig) -> tuple[Path, Path]:
    """Return the regular and italic variable base paths in stable order."""
    return (
        config.output.dir / config.output.regular_variable,
        config.output.dir / config.output.italic_variable,
    )


def published_digest(config: CJKBuildConfig, mode: str) -> str | None:
    """Read the committed SHA-256 digest for a preset static or variable base."""
    path = static_hash_path(config) if mode == "static" else variable_hash_path(config)
    try:
        digest = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None
    return digest if HASH_PATTERN.fullmatch(digest) else None


def has_valid_variable_base(config: CJKBuildConfig) -> bool:
    """True when both local variable base fonts match the published digest."""
    digest = published_digest(config, "variable")
    if not digest:
        return False
    try:
        return hash_files({p.name: p for p in variable_paths(config)}) == digest
    except (OSError, ValueError):
        return False


def has_valid_static_base(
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
                with staging_dir(
                    TEMP_DIR / "cjk" / f"static-verify-{archive_path.stem}"
                ) as extract_dir:
                    archive.extractall(extract_dir)
                    actual_hash = hash_directory(extract_dir)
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
                with staging_dir(
                    TEMP_DIR / "cjk" / f"variable-verify-{archive_path.stem}"
                ) as extract_dir:
                    archive.extractall(extract_dir)
                    actual_hash = _verify_variable_directory(
                        names,
                        extract_dir,
                    )
            else:
                actual_hash = _verify_variable_directory(names, extracted_dir)
    except BadZipFile as error:
        raise ValueError(f"Invalid variable archive: {archive_path}") from error

    if actual_hash != expected_hash:
        raise ArchiveDigestMismatch(
            f"Variable archive hash mismatch: expected {expected_hash}, got {actual_hash}"
        )
