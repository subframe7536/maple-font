"""On-demand loader for the optional ``maple_font_native`` PyO3 wheel.

Plain Latin builds never trigger a download. Callers running NF/CJK stages may
invoke :func:`load_native_module` to fetch, SHA-256 verify, extract, and import
the matching precompiled wheel into a persistent cache directory without
mutating the active virtual environment or requiring Rust.
"""

from __future__ import annotations

import os
import platform
import shutil
import sys
import sysconfig
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zipfile import ZipFile

from scripts.utils.downloads import (
    GITHUB_HOST,
    _extract_zip_safely,
    download_file,
    github_mirror_from_config,
)
from scripts.utils.hashing import hash_file
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Mapping

MODULE_NAME = "maple_font_native"
NATIVE_VERSION = "0.1.0"
ENV_DISABLE_NATIVE = "MAPLE_NO_NATIVE"
ENV_NATIVE_CACHE_DIR = "MAPLE_NATIVE_CACHE_DIR"
DEFAULT_CACHE_DIR = Path(".maple-downloads") / "native"
_MARKER_FILE = ".wheel-sha256"
_FALSY_ENV_VALUES = frozenset({"", "0", "false", "no", "off"})


@dataclass(frozen=True, slots=True)
class NativeWheelAsset:
    """Release metadata for a single platform-specific precompiled wheel."""

    filename: str
    url: str
    sha256: str


# Populated when CI attaches precompiled `maple-font-native` wheels to a GitHub
# release. Missing or empty entries cleanly fall back to pure-Python fontTools.
NATIVE_WHEEL_MANIFEST: Mapping[str, NativeWheelAsset] = {}


def is_native_disabled() -> bool:
    """Return True when the user explicitly disabled native acceleration."""
    raw = os.environ.get(ENV_DISABLE_NATIVE, "").strip().lower()
    return raw not in _FALSY_ENV_VALUES


def detect_platform_key() -> str | None:
    """Return the manifest key for the current OS, architecture, and libc."""
    machine = platform.machine().lower()
    arch = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "arm64": "aarch64",
        "aarch64": "aarch64",
    }.get(machine)
    if arch is None:
        return None

    if sys.platform == "win32":
        return f"windows-{arch}" if arch == "x86_64" else None
    if sys.platform == "darwin":
        return f"macos-{arch}"
    if sys.platform.startswith("linux"):
        libc = "musl" if _is_musl_linux() else "gnu"
        return f"linux-{arch}-{libc}"
    return None


def _is_musl_linux() -> bool:
    soabi = (sysconfig.get_config_var("SOABI") or "").lower()
    if "musl" in soabi:
        return True
    libc_name, _ = platform.libc_ver()
    return "musl" in libc_name.lower()


def resolve_cache_dir(cache_dir: Path | None = None) -> Path:
    """Return the persistent native wheel cache directory (outside ``fonts/``)."""
    if cache_dir is not None:
        return cache_dir
    configured = os.environ.get(ENV_NATIVE_CACHE_DIR, "").strip()
    if configured:
        return Path(configured)
    return DEFAULT_CACHE_DIR


def _install_dir(base_dir: Path, version: str, platform_key: str) -> Path:
    return base_dir / f"{version}-{platform_key}"


def _is_installed(install_dir: Path, expected_sha256: str) -> bool:
    marker = install_dir / _MARKER_FILE
    if not marker.is_file():
        return False
    return marker.read_text(encoding="utf-8").strip().lower() == expected_sha256.lower()


def _extract_wheel(wheel_path: Path, install_dir: Path, sha256: str) -> None:
    staging = install_dir.with_name(f".{install_dir.name}.tmp")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        with ZipFile(wheel_path, "r") as archive:
            _extract_zip_safely(archive, staging)
        (staging / _MARKER_FILE).write_text(f"{sha256.lower()}\n", encoding="utf-8")
        if install_dir.exists():
            shutil.rmtree(install_dir)
        staging.replace(install_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def ensure_native_wheel(
    *,
    manifest: Mapping[str, NativeWheelAsset] = NATIVE_WHEEL_MANIFEST,
    version: str = NATIVE_VERSION,
    cache_dir: Path | None = None,
    github_mirror: str | None = None,
    allow_download: bool = True,
) -> Path | None:
    """Return the extracted wheel directory if available, downloading if allowed."""
    platform_key = detect_platform_key()
    if platform_key is None:
        logger.debug("No native wheel tag mapping for current platform")
        return None
    asset = manifest.get(platform_key)
    if asset is None or not asset.url or not asset.sha256:
        logger.debug(
            "No precompiled native wheel published for platform=%s", platform_key
        )
        return None

    base_dir = resolve_cache_dir(cache_dir)
    install_dir = _install_dir(base_dir, version, platform_key)
    if _is_installed(install_dir, asset.sha256):
        return install_dir

    wheel_path = base_dir / asset.filename
    if not wheel_path.is_file():
        if not allow_download:
            return None
        base_dir.mkdir(parents=True, exist_ok=True)
        mirror = github_mirror if github_mirror is not None else _safe_mirror()
        logger.info("Download native accelerator wheel: %s", asset.filename)
        download_file(asset.url, str(wheel_path), github_mirror=mirror)

    actual_sha = hash_file(wheel_path)
    if actual_sha.lower() != asset.sha256.lower():
        wheel_path.unlink(missing_ok=True)
        raise ValueError(
            f"SHA-256 mismatch for native wheel {asset.filename}: "
            f"expected {asset.sha256}, got {actual_sha}"
        )

    _extract_wheel(wheel_path, install_dir, actual_sha)
    return install_dir


def _safe_mirror() -> str:
    try:
        return github_mirror_from_config()
    except (OSError, ValueError):
        return GITHUB_HOST


def load_native_module(
    *,
    manifest: Mapping[str, NativeWheelAsset] = NATIVE_WHEEL_MANIFEST,
    version: str = NATIVE_VERSION,
    cache_dir: Path | None = None,
    github_mirror: str | None = None,
    allow_download: bool = True,
) -> Any | None:
    """Import ``maple_font_native`` from the environment or cached wheel.

    Returns ``None`` (and logs a debug/warning message) when disabled, running
    on an unsupported platform, offline, or when no wheel is published yet.
    """
    if is_native_disabled():
        logger.debug("Native accelerator disabled via %s", ENV_DISABLE_NATIVE)
        return None

    if MODULE_NAME in sys.modules:
        return sys.modules[MODULE_NAME]

    try:
        return import_module(MODULE_NAME)
    except ImportError:
        pass

    try:
        install_dir = ensure_native_wheel(
            manifest=manifest,
            version=version,
            cache_dir=cache_dir,
            github_mirror=github_mirror,
            allow_download=allow_download,
        )
    except Exception as error:
        logger.warning(
            "Failed to prepare native wheel; falling back to Python: %s", error
        )
        return None

    if install_dir is None:
        return None

    install_str = str(install_dir.resolve())
    if install_str not in sys.path:
        sys.path.insert(0, install_str)
    try:
        return import_module(MODULE_NAME)
    except ImportError as error:
        logger.warning(
            "Failed to import %s from %s; falling back to Python: %s",
            MODULE_NAME,
            install_dir,
            error,
        )
        return None
