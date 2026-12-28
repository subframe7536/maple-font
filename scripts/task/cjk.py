from __future__ import annotations

import argparse
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

from scripts.cjk.archive import (
    verify_static_archive,
    verify_variable_archive,
)
from scripts.cjk.builder.runner import build_cjk_fonts
from scripts.cjk.cli import (
    add_cjk_arguments,
    apply_cli_overrides,
    config_from_cli,
)
from scripts.cjk.config.parser import config_from_json
from scripts.cjk.masters import apply_unicode_override
from scripts.cjk.presets import CJKPresetId, build_preset_config, list_presets
from scripts.config.resolver import resolve_default_build_config
from scripts.pipeline.cache import BuildCache
from scripts.pipeline.format.cjk.base import (
    static_base_cache_prefix,
    variable_base_cache_name,
)
from scripts.task.base import Task
from scripts.utils.downloads import github_mirror_from_config
from scripts.utils.logging import build_log
from scripts.utils.native import NATIVE_MANIFEST_TTL_SECONDS, load_native_module

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig


def _invalidate_cjk_base_records(config: CJKBuildConfig) -> None:
    BuildCache.invalidate_records_on_disk(
        [variable_base_cache_name(config)],
        prefixes=(static_base_cache_prefix(config),),
    )


def parse_preset_ids(value: str) -> tuple[CJKPresetId, ...]:
    """Parse and validate comma-separated built-in CJK preset IDs."""
    preset_ids = tuple(part.strip() for part in value.split(","))
    valid_preset_ids = list_presets()
    invalid_preset_ids = tuple(
        preset_id for preset_id in preset_ids if preset_id not in valid_preset_ids
    )
    if invalid_preset_ids:
        valid = ", ".join(valid_preset_ids)
        invalid = ", ".join(invalid_preset_ids)
        raise argparse.ArgumentTypeError(
            f"invalid CJK preset(s): {invalid}; choose from: {valid}"
        )
    return tuple(cast("CJKPresetId", preset_id) for preset_id in preset_ids)


class CJKTask(Task):
    def register(
        self, subparsers: argparse._SubParsersAction[argparse.ArgumentParser]
    ) -> argparse.ArgumentParser:
        parser = subparsers.add_parser(
            "cjk", help="Build preset or custom CJK base font"
        )
        actions = parser.add_subparsers(dest="cjk_action")
        validate_parser = actions.add_parser(
            "cache-validate", help="Validate a CJK base archive against its hash"
        )
        validate_parser.add_argument("--archive", type=Path, required=True)
        validate_parser.add_argument(
            "--hash", dest="hash_file", type=Path, required=True
        )
        validate_parser.add_argument(
            "--kind",
            choices=("static", "variable"),
            default="static",
            help="Archive kind to validate (default: static)",
        )
        parser.add_argument(
            "--preset",
            type=parse_preset_ids,
            metavar="PRESET[,PRESET...]",
            help="Use one or more built-in CJK presets",
        )
        add_cjk_arguments(parser)
        return parser

    def run(self, args: argparse.Namespace) -> None:
        if args.cjk_action == "cache-validate":
            build_log.info("Validate CJK archive: %s", args.archive)
            if args.kind == "variable":
                verify_variable_archive(args.archive, args.hash_file)
            else:
                verify_static_archive(args.archive, args.hash_file)
            return

        github_mirror = github_mirror_from_config()
        load_native_module(
            github_mirror=github_mirror,
            allow_download=True,
            max_age_seconds=NATIVE_MANIFEST_TTL_SECONDS,
        )
        if args.preset:
            for preset_id in args.preset:
                config = build_preset_config(preset_id)
                config = apply_cli_overrides(config, args, github_mirror=github_mirror)
                config = apply_unicode_override(config, args.unicodes)
                build_cjk_fonts(
                    config,
                    resolve_default_build_config(),
                    args.vf_only,
                    github_mirror=github_mirror,
                    before_replace_variable=partial(
                        _invalidate_cjk_base_records, config
                    ),
                )
            return

        config = (
            apply_cli_overrides(
                config_from_json(args.config), args, github_mirror=github_mirror
            )
            if args.config
            else config_from_cli(args)
        )
        config = apply_unicode_override(config, args.unicodes)
        build_cjk_fonts(
            config,
            resolve_default_build_config(),
            args.vf_only,
            github_mirror=github_mirror,
            before_replace_variable=partial(_invalidate_cjk_base_records, config),
        )
