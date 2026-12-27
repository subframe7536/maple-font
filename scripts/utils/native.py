"""On-demand loader for the optional ``maple_font_native`` PyO3 wheel.

Plain Latin builds never trigger a download. Callers running NF/CJK stages may
invoke :func:`load_native_module` to fetch, SHA-256 verify, extract, and import
the matching precompiled wheel into a persistent cache directory without
mutating the active virtual environment or requiring Rust.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import sysconfig
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from scripts.utils.downloads import (
    GITHUB_HOST,
    _extract_zip_safely,
    download_file,
    github_mirror_from_config,
)
from scripts.utils.hashing import hash_file
from scripts.utils.logging import logger

MODULE_NAME = "maple_font_native"
NATIVE_VERSION = "0.1.0"
NATIVE_RELEASE_REPO = "subframe7536/maple-font"
NATIVE_RELEASE_TAG = "build-font-wheel"
NATIVE_MANIFEST_FILENAME = "manifest.json"
NATIVE_MANIFEST_URL = (
    f"https://github.com/{NATIVE_RELEASE_REPO}/releases/download/"
    f"{NATIVE_RELEASE_TAG}/{NATIVE_MANIFEST_FILENAME}"
)
ENV_DISABLE_NATIVE = "MAPLE_NO_NATIVE"
ENV_NATIVE_CACHE_DIR = "MAPLE_NATIVE_CACHE_DIR"
ENV_NATIVE_MANIFEST_URL = "MAPLE_NATIVE_MANIFEST_URL"
DEFAULT_CACHE_DIR = Path(".maple-downloads") / "native"
NATIVE_MANIFEST_TTL_SECONDS = 3600.0
_MARKER_FILE = ".wheel-sha256"
_FALSY_ENV_VALUES = frozenset({"", "0", "false", "no", "off"})


@dataclass(frozen=True, slots=True)
class NativeWheelAsset:
    """Release metadata for a single platform-specific precompiled wheel."""

    filename: str
    url: str
    sha256: str


# Optional static pin override. When empty (the default), the loader reads the
# rolling ``manifest.json`` published in the fixed ``build-font-wheel`` release
# tag whose assets are replaced in place on every update.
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


def resolve_manifest_url(manifest_url: str | None = None) -> str:
    """Return the manifest URL for the rolling ``build-font-wheel`` release."""
    if manifest_url is not None:
        return manifest_url
    configured = os.environ.get(ENV_NATIVE_MANIFEST_URL, "").strip()
    return configured or NATIVE_MANIFEST_URL


def parse_native_manifest(raw: Mapping[str, Any]) -> dict[str, NativeWheelAsset]:
    """Parse ``manifest.json`` into platform-keyed :class:`NativeWheelAsset` entries."""
    wheels_raw = raw.get("wheels")
    if not isinstance(wheels_raw, Mapping):
        return {}
    result: dict[str, NativeWheelAsset] = {}
    for platform_key, entry in wheels_raw.items():
        if not isinstance(platform_key, str) or not isinstance(entry, Mapping):
            continue
        filename = entry.get("filename")
        url = entry.get("url")
        sha256 = entry.get("sha256")
        if (
            isinstance(filename, str)
            and filename
            and isinstance(url, str)
            and url
            and isinstance(sha256, str)
            and len(sha256) == 64
        ):
            result[platform_key] = NativeWheelAsset(
                filename=filename,
                url=url,
                sha256=sha256.lower(),
            )
    return result


def _read_cached_manifest(manifest_path: Path) -> dict[str, NativeWheelAsset]:
    if not manifest_path.is_file():
        return {}
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, Mapping):
        return {}
    return parse_native_manifest(raw)


def resolve_native_manifest(
    *,
    manifest: Mapping[str, NativeWheelAsset] | None = None,
    manifest_url: str | None = None,
    cache_dir: Path | None = None,
    github_mirror: str | None = None,
    allow_download: bool = False,
    max_age_seconds: float | None = None,
) -> Mapping[str, NativeWheelAsset]:
    """Resolve the active wheel manifest from overrides, cache, or remote release."""
    if manifest is not None:
        return manifest
    if NATIVE_WHEEL_MANIFEST:
        return NATIVE_WHEEL_MANIFEST

    base_dir = resolve_cache_dir(cache_dir)
    manifest_path = base_dir / NATIVE_MANIFEST_FILENAME
    cached = _read_cached_manifest(manifest_path)
    if not allow_download:
        return cached
    if (
        cached
        and max_age_seconds is not None
        and manifest_path.is_file()
        and (time.time() - manifest_path.stat().st_mtime) < max_age_seconds
    ):
        return cached

    base_dir.mkdir(parents=True, exist_ok=True)
    staging = base_dir / f".{NATIVE_MANIFEST_FILENAME}.tmp"
    mirror = github_mirror if github_mirror is not None else _safe_mirror()
    url = resolve_manifest_url(manifest_url)
    try:
        download_file(url, str(staging), github_mirror=mirror)
        raw = json.loads(staging.read_text(encoding="utf-8"))
        if not isinstance(raw, Mapping):
            raise ValueError("native manifest root must be a JSON object")
        parsed = parse_native_manifest(raw)
        if not parsed:
            raise ValueError("native manifest contains no valid wheel entries")
        staging.replace(manifest_path)
        return parsed
    except Exception as error:
        staging.unlink(missing_ok=True)
        if cached:
            logger.debug(
                "Using cached native wheel manifest after refresh error: %s", error
            )
            return cached
        logger.debug("Could not fetch native wheel manifest: %s", error)
        return {}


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


def _download_wheel(
    asset: NativeWheelAsset,
    wheel_path: Path,
    base_dir: Path,
    github_mirror: str | None,
) -> None:
    base_dir.mkdir(parents=True, exist_ok=True)
    mirror = github_mirror if github_mirror is not None else _safe_mirror()
    logger.info("Download native accelerator wheel: %s", asset.filename)
    download_file(asset.url, str(wheel_path), github_mirror=mirror)


def ensure_native_wheel(
    *,
    manifest: Mapping[str, NativeWheelAsset] | None = None,
    manifest_url: str | None = None,
    version: str = NATIVE_VERSION,
    cache_dir: Path | None = None,
    github_mirror: str | None = None,
    allow_download: bool = False,
    max_age_seconds: float | None = None,
) -> Path | None:
    """Return the extracted wheel directory if available, downloading if allowed."""
    platform_key = detect_platform_key()
    if platform_key is None:
        logger.debug("No native wheel tag mapping for current platform")
        return None
    active_manifest = resolve_native_manifest(
        manifest=manifest,
        manifest_url=manifest_url,
        cache_dir=cache_dir,
        github_mirror=github_mirror,
        allow_download=allow_download,
        max_age_seconds=max_age_seconds,
    )
    asset = active_manifest.get(platform_key)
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
    downloaded_now = False
    if not wheel_path.is_file():
        if not allow_download:
            return None
        _download_wheel(asset, wheel_path, base_dir, github_mirror)
        downloaded_now = True

    actual_sha = hash_file(wheel_path)
    if actual_sha.lower() != asset.sha256.lower():
        wheel_path.unlink(missing_ok=True)
        # Rolling `build-font-wheel` assets replace files in place; re-fetch once
        # when an older cached wheel no longer matches the refreshed manifest.
        if allow_download and not downloaded_now:
            _download_wheel(asset, wheel_path, base_dir, github_mirror)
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
    manifest: Mapping[str, NativeWheelAsset] | None = None,
    manifest_url: str | None = None,
    version: str = NATIVE_VERSION,
    cache_dir: Path | None = None,
    github_mirror: str | None = None,
    allow_download: bool = False,
    max_age_seconds: float | None = None,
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
            manifest_url=manifest_url,
            version=version,
            cache_dir=cache_dir,
            github_mirror=github_mirror,
            allow_download=allow_download,
            max_age_seconds=max_age_seconds,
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
