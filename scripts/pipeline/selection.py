"""Which outputs to build: what the config asks for, minus what is already up to date."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.pipeline.format.cjk.base import CJKDigestMemo
from scripts.pipeline.format.cjk.output import CJKOutput
from scripts.pipeline.format.cjk.static import CJKStatic
from scripts.pipeline.format.cjk.variable import CJKVariable
from scripts.pipeline.format.nerd_font.static import NerdFont
from scripts.pipeline.format.nerd_font.variable import NerdFontVariable
from scripts.pipeline.format.otf import Otf
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.format.ttf_autohint import TtfAutohint
from scripts.pipeline.format.variable import Variable
from scripts.pipeline.format.woff2 import Woff2
from scripts.pipeline.paths import INTERNAL, OUT
from scripts.utils.files import newest_mtime
from scripts.utils.hashing import hash_json
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.cache import BuildCache
    from scripts.pipeline.output import Layout, Output


def cjk_outputs(cfg: ResolvedConfig) -> list[CJKOutput]:
    """Every CJK output the config asks for; Nerd Font profiles come first."""
    kind = CJKVariable if cfg.cjk_output_format == "variable" else CJKStatic
    nf_available = cfg.nerd_font.enable and (
        kind is CJKVariable or not cfg.nerd_font.variable
    )
    outputs: list[CJKOutput] = []
    for entry in cfg.get_selected_cjk_entries():
        nf = nf_available and entry.common_options.with_nerd_font
        if nf:
            label = cfg.get_nf_variant().cjk_directory_name(entry.locale_name)
            outputs.append(kind(cfg, entry, label, nf=True))
        if not nf or cfg.use_cjk_both:
            outputs.append(kind(cfg, entry, entry.locale_name, nf=False))
    return outputs


class OutputPlanner:
    """Every output type that can take part in this build, looked up by name."""

    def __init__(self, cfg: ResolvedConfig, cache: BuildCache) -> None:
        self.cfg = cfg
        self.cache = cache
        self._cjk_memo = CJKDigestMemo()
        self._cjk = cjk_outputs(cfg)
        for output in self._cjk:
            output.cache = cache
            output.memo = self._cjk_memo
        self._by_name = {
            output.name: output
            for output in [
                Variable(cfg),
                Ttf(cfg),
                TtfAutohint(cfg),
                Otf(cfg),
                Woff2(cfg),
                NerdFont(cfg),
                NerdFontVariable(cfg),
                *self._cjk,
            ]
        }
        self._keys: dict[str, str] = {}
        self._inputs: dict[str, list[Path]] = {}
        self._input_mtimes: dict[Path, int | None] = {}
        self._up_to_date: dict[str, bool] = {}
        self._wanted_names: frozenset[str] = frozenset(
            output.name for output in self.wanted()
        )
        self._validate_output_directories()

    def _validate_output_directories(self) -> None:
        """Reject output directory aliases before one output can prune another."""
        directories: dict[str, str] = {}
        reserved = {"archive", "temp", ".cache"}
        for output in self._by_name.values():
            dirname = output.dirname()
            key = dirname.casefold()
            if key in reserved:
                raise ValueError(
                    f"Output {output.name!r} uses reserved output directory {dirname!r}"
                )
            previous = directories.get(key)
            if previous is not None:
                raise ValueError(
                    f"OutputPlanner {previous!r} and {output.name!r} share output directory "
                    f"{dirname!r}"
                )
            directories[key] = output.name

    def get(self, name: str) -> Output:
        return self._by_name[name]

    def wanted(self) -> list[Output]:
        """The outputs the config asks for, upstream ones first."""
        cfg = self.cfg
        names = [
            name
            for name, enabled in (
                ("variable", cfg.wants_format("variable")),
                ("ttf", cfg.wants_format("ttf")),
                ("ttf-autohint", cfg.wants_format("ttf-autohint")),
                ("otf", cfg.wants_format("otf") and not cfg.debug),
                ("woff2", cfg.wants_format("woff2") and not cfg.debug),
            )
            if enabled
        ]
        if cfg.nerd_font.enable:
            names.append("nf-variable" if cfg.nerd_font.variable else "nf")
        return [self.get(name) for name in names] + self._cjk

    def key(self, output: Output) -> str:
        """Hash of the output's own config and the keys of everything it is made from."""
        if output.name not in self._keys:
            self._keys[output.name] = hash_json(
                {
                    "own": output.key(),
                    "deps": [self.key(self.get(dep)) for dep in output.deps()],
                }
            )
        return self._keys[output.name]

    def refresh_key(self, output: Output) -> str:
        """Recompute and cache ``output``'s key after upstream artifacts changed."""
        self._keys.pop(output.name, None)
        return self.key(output)

    def public_files(self, output: Output) -> list[Path]:
        return output.files(OUT / output.dirname())

    def _all_inputs(self, output: Output) -> list[Path]:
        """Files whose modification time can invalidate ``output``, including upstream inputs."""
        if output.name not in self._inputs:
            paths = list(output.inputs())
            for dep in output.deps():
                paths.extend(self._all_inputs(self.get(dep)))
            self._inputs[output.name] = list(dict.fromkeys(paths))
        return self._inputs[output.name]

    def _latest_inputs_mtime(self, inputs: list[Path]) -> int | None:
        latest = 0
        for path in inputs:
            if path not in self._input_mtimes:
                self._input_mtimes[path] = (
                    newest_mtime([path]) if path.exists() else None
                )
            mtime = self._input_mtimes[path]
            if mtime is None:
                return None
            latest = max(latest, mtime)
        return latest

    def is_up_to_date(self, output: Output) -> bool:
        """True when the finished files in ``fonts/`` can be used as they are."""
        if output.name not in self._up_to_date:
            if output.force_rebuild():
                self._up_to_date[output.name] = False
                return False
            if (
                isinstance(output, CJKOutput)
                and not output.base_state(self.cache).ready
            ):
                self._up_to_date[output.name] = False
                return False
            deps = [self.get(dep) for dep in output.deps()]
            inputs = list(self._all_inputs(output))
            for dep in deps:
                if self.is_up_to_date(dep):
                    inputs.extend(self.public_files(dep))
                elif dep.name in self._wanted_names:
                    self._up_to_date[output.name] = False
                    return False
            inputs_mtime = self._latest_inputs_mtime(inputs)
            if inputs_mtime is None:
                self._up_to_date[output.name] = False
                return False
            if isinstance(output, Ttf) and output.name == "ttf":
                output.styles_to_build = [
                    style
                    for style in output.configured_styles()
                    if not output.public_style_is_fresh(
                        self.cache, style, inputs, inputs_mtime=inputs_mtime
                    )
                ]
                self._up_to_date[output.name] = not output.styles_to_build
                return self._up_to_date[output.name]
            self._up_to_date[output.name] = self.cache.is_valid(
                output.name,
                self.key(output),
                self.public_files(output),
                inputs,
                inputs_mtime=inputs_mtime,
            )
        return self._up_to_date[output.name]

    def stale(self) -> list[Output]:
        """What has to be built, with what each output is made from before it."""
        stale: list[Output] = []
        for output in self.wanted():
            self._add_if_stale(output, stale)
            if output not in stale:
                logger.info("Reuse cached %s outputs", output.name)
        return stale

    def _add_if_stale(self, output: Output, stale: list[Output]) -> None:
        if output in stale or self.is_up_to_date(output):
            return
        for dep in output.deps():
            self._add_if_stale(self.get(dep), stale)
        stale.append(output)

    def layout(self, stale: list[Output]) -> Layout:
        """Directory of every output used in this run.

        OutputPlanner that nobody asked for but others need are built in a private
        directory, and finished ones are read from where they already are.
        """
        wanted = self.wanted()
        private = set(stale) - set(wanted)
        layout: Layout = {}
        pending = list(wanted)
        while pending:
            output = pending.pop()
            if output.name not in layout:
                root = INTERNAL if output in private else OUT
                layout[output.name] = root / output.dirname()
                pending.extend(self.get(dep) for dep in output.deps())
        return layout
