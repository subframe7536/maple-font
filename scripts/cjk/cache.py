from __future__ import annotations

import hashlib
import re
import tempfile
from dataclasses import asdict, dataclass
from os import scandir
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Literal, Protocol
from zipfile import BadZipFile, ZipFile, ZipInfo

from scripts.font_ops.fonttools import load_font
from scripts.utils.downloads import cached_download_path
from scripts.utils.files import atomic_output
from scripts.utils.hashing import hash_directory, hash_file, hash_files, hash_json
from scripts.utils.version import tool_versions

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts.cjk.config.models import CJKBuildConfig, CJKSourceConfig
    from scripts.config.base import ResolvedCJKBuildEntry

_SCRIPTS = Path(__file__).resolve().parents[1]
_SKIP_CODE_DIRS = frozenset({"__pycache__", "tests"})
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
VARIABLE_NAME_PATTERN = re.compile(
    r"^MapleMono-(?P<locale>[A-Za-z0-9]+)(?P<italic>-Italic)?-VF\.ttf$"
)
CJKBaseKind = Literal["local", "archive-static", "archive-variable"]


@dataclass(frozen=True, slots=True)
class CJKBaseState:
    """Resolved identity and readiness of an entry's upstream CJK base."""

    identity: str | None
    kind: CJKBaseKind | None
    ready: bool


class CJKBaseCacheStore(Protocol):
    """Minimal cache contract consumed by CJK base resolution without importing pipeline."""

    enabled: bool
    memo: CJKDigestMemo

    def has_valid(self, name: str, key: str, files: Iterable[Path]) -> bool: ...

    def persist_records(
        self, records: Mapping[str, str], files: Mapping[str, Iterable[Path]]
    ) -> None: ...

    def invalidate_records(
        self, names: Iterable[str], *, prefixes: Iterable[str] = ()
    ) -> None: ...


class CJKDigestMemo:
    """Per-build cache of expensive file and code digests."""

    def __init__(self) -> None:
        self._code_digest: str | None = None
        self._tools: dict[str, str] | None = None
        self._files: dict[Path, str | None] = {}

    def code_digest(self, *, refresh: bool = False) -> str:
        if refresh or self._code_digest is None:
            self._code_digest = base_code_digest()
        return self._code_digest

    def tools(self) -> dict[str, str]:
        if self._tools is None:
            self._tools = tool_versions("fonttools", "skia-pathops")
        return self._tools

    def file_digest(self, path: Path, *, refresh: bool = False) -> str | None:
        if refresh or path not in self._files:
            try:
                self._files[path] = hash_file(path)
            except (OSError, ValueError):
                self._files[path] = None
        return self._files[path]

    def source_digest(
        self,
        source: CJKSourceConfig,
        *,
        source_path: Path | None = None,
        refresh: bool = False,
    ) -> str | None:
        download = source.download
        if download is not None:
            cached = cached_download_path(
                source.path, download.url, download.path_in_archive, download.sha256
            )
            if cached is None or not cached.is_file() or cached.is_symlink():
                return None
            digest = self.file_digest(cached, refresh=refresh)
            if digest is None or digest != cached.parent.name:
                return None
            if download.sha256 is not None and digest != download.sha256.lower():
                return None
            return digest
        return self.file_digest(
            source.path if source_path is None else source_path, refresh=refresh
        )


def variable_base_cache_name(config: CJKBuildConfig) -> str:
    """Return the build-cache record name for a locale's variable base pair."""
    return f"cjk-base-vf:{config.locale_name.lower()}"


def static_base_cache_prefix(config: CJKBuildConfig) -> str:
    """Return the build-cache key prefix for a locale's static base styles."""
    return f"cjk-base-static:{config.locale_name.lower()}:"


def static_base_cache_name(config: CJKBuildConfig, style: str) -> str:
    """Return the build-cache record name for one static base style."""
    return f"{static_base_cache_prefix(config)}{style}"


def static_hash_path(config: CJKBuildConfig) -> Path:
    """Return the sidecar hash path for a generated static base."""
    return config.output.dir / config.output.static_hash


def variable_hash_path(config: CJKBuildConfig) -> Path:
    """Return the sidecar hash path for generated variable base fonts."""
    return config.output.dir / config.output.variable_hash


def base_code_digest() -> str:
    """Return a deterministic SHA-256 digest of CJK base generator Python sources."""
    hasher = hashlib.sha256()
    files: list[tuple[str, Path]] = []
    for root in (_SCRIPTS / "cjk", _SCRIPTS / "font_ops"):
        if not root.is_dir():
            continue
        pending = [root]
        while pending:
            directory = pending.pop()
            with scandir(directory) as entries:
                for entry in entries:
                    if entry.name in _SKIP_CODE_DIRS:
                        continue
                    path = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False) and path.suffix == ".py":
                        files.append((path.relative_to(_SCRIPTS).as_posix(), path))
    for rel, path in sorted(files):
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(bytes.fromhex(hash_file(path)))
    return hasher.hexdigest()


def local_variable_base_key(
    config: CJKBuildConfig,
    *,
    memo: CJKDigestMemo | None = None,
    source_path: Path | None = None,
    refresh: bool = False,
) -> str | None:
    """Return the local-source identity key for a CJK variable base pair."""
    active = CJKDigestMemo() if memo is None else memo
    source_digest = active.source_digest(
        config.source, source_path=source_path, refresh=refresh
    )
    feature_digest = active.file_digest(config.feature_font_path, refresh=refresh)
    if source_digest is None or feature_digest is None:
        return None
    download = config.source.download
    payload = {
        "locale_name": config.locale_name,
        "source": {
            "sha256": source_digest,
            "masters": {
                str(weight): dict(axes)
                for weight, axes in sorted(config.source.masters.items())
            },
            "drop_tables": list(config.source.drop_tables),
            "download": (
                {
                    "url": download.url,
                    "path_in_archive": download.path_in_archive,
                    "sha256": download.sha256,
                }
                if download is not None
                else None
            ),
        },
        "unicode": {
            "ranges": [list(pair) for pair in config.unicode.ranges],
            "filter_encoding": config.unicode.filter_encoding,
            "exclude_feature_codepoints": config.unicode.exclude_feature_codepoints,
        },
        "transform": asdict(config.transform),
        "naming": asdict(config.naming),
        "metrics": {
            "hhea": config.hhea_metrics,
            "os2": config.os2_metrics,
            "post": config.post_metrics,
        },
        "feature_font_sha256": feature_digest,
        "code_sha256": active.code_digest(),
        "tools": active.tools(),
    }
    return f"local:{hash_json(payload)}"


def static_base_style_key(
    config: CJKBuildConfig,
    style: str,
    vf_identity: str,
    *,
    memo: CJKDigestMemo | None = None,
) -> str | None:
    """Return the identity key for one static base style instantiated from a VF pair."""
    active = CJKDigestMemo() if memo is None else memo
    feature_digest = active.file_digest(config.feature_font_path)
    if feature_digest is None:
        return None
    payload = {
        "vf": vf_identity,
        "style": style,
        "locale_name": config.locale_name,
        "naming": asdict(config.naming),
        "italic_angle": config.transform.italic_angle,
        "target_advance_width": config.transform.target_advance_width,
        "feature_font_sha256": feature_digest,
        "code_sha256": active.code_digest(),
        "tools": active.tools(),
    }
    return f"static:{hash_json(payload)}"


def published_digest(config: CJKBuildConfig, mode: str) -> str | None:
    path = static_hash_path(config) if mode == "static" else variable_hash_path(config)
    try:
        digest = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None
    return digest if HASH_PATTERN.fullmatch(digest) else None


def archive_base_key(config: CJKBuildConfig, mode: str) -> str | None:
    """Return the published-archive identity key for a preset static or variable base."""
    digest = published_digest(config, mode)
    return f"archive:{digest}" if digest else None


def _all_static_styles_valid(
    cache: CJKBaseCacheStore,
    config: CJKBuildConfig,
    styles: list[str],
    vf_identity: str,
) -> bool:
    if not cache.enabled or not styles:
        return False
    static_dir = config.output.dir / config.output.static_dir
    prefix = config.naming.static_file_prefix
    for style in styles:
        expected = static_base_style_key(config, style, vf_identity, memo=cache.memo)
        if expected is None or not cache.has_valid(
            static_base_cache_name(config, style),
            expected,
            [static_dir / f"{prefix}-{style}.ttf"],
        ):
            return False
    return True


def resolve_cjk_base_state(
    entry: ResolvedCJKBuildEntry,
    mode: Literal["static", "variable"],
    styles: Iterable[str] = (),
    cache: CJKBaseCacheStore | None = None,
) -> CJKBaseState:
    """Single source of truth for an entry's upstream CJK base identity and readiness."""
    config = entry.build_config
    style_list = list(styles)
    local_key = (
        local_variable_base_key(config, memo=cache.memo) if cache is not None else None
    )
    local_vf_ready = (
        cache is not None
        and cache.enabled
        and local_key is not None
        and cache.has_valid(
            variable_base_cache_name(config), local_key, variable_paths(config)
        )
    )
    if mode == "variable":
        if local_vf_ready:
            return CJKBaseState(local_key, "local", True)
        if entry.download_locale:
            if has_valid_variable_base(config):
                return CJKBaseState(
                    archive_base_key(config, "variable"), "archive-variable", True
                )
            return CJKBaseState(archive_base_key(config, "variable"), None, False)
        return CJKBaseState(local_key, None, False)

    # Static priority matches CJKBaseResolver and scripts/cjk/README.md:
    # check ready static sources before falling back to an uninstantiated VF.
    if (
        local_vf_ready
        and cache is not None
        and local_key is not None
        and _all_static_styles_valid(cache, config, style_list, local_key)
    ):
        return CJKBaseState(local_key, "local", True)

    if entry.download_locale:
        static_dir = config.output.dir / config.output.static_dir
        if has_valid_cjk_static_cache(config, static_dir, set(style_list)):
            return CJKBaseState(
                archive_base_key(config, "static"), "archive-static", True
            )
        if has_valid_variable_base(config):
            archive_key = archive_base_key(config, "variable")
            if (
                cache is not None
                and archive_key is not None
                and _all_static_styles_valid(cache, config, style_list, archive_key)
            ):
                return CJKBaseState(archive_key, "archive-variable", True)
            if not local_vf_ready:
                return CJKBaseState(archive_key, "archive-variable", False)

    if local_vf_ready:
        return CJKBaseState(local_key, "local", False)
    if entry.download_locale:
        return CJKBaseState(archive_base_key(config, "static"), None, False)
    return CJKBaseState(local_key, None, False)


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
