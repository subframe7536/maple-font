"""Which outputs to build: what the config asks for, minus what is already up to date."""

from __future__ import annotations

from operator import attrgetter
from typing import TYPE_CHECKING

from scripts.pipeline.cjk import cjk_outputs
from scripts.pipeline.format.otf import Otf
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.format.ttf_autohint import TtfAutohint
from scripts.pipeline.format.variable import Variable
from scripts.pipeline.format.woff2 import Woff2
from scripts.pipeline.nerd_font.static import NerdFont
from scripts.pipeline.nerd_font.variable import NerdFontVariable
from scripts.pipeline.outputs import INTERNAL, OUT, Layout, Output
from scripts.utils.hashing import hash_json
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.cache import Cache


class Outputs:
    """Every output type that can take part in this build, looked up by name."""

    def __init__(self, cfg: ResolvedConfig, cache: Cache) -> None:
        self.cfg = cfg
        self.cache = cache
        self._cjk = cjk_outputs(cfg)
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
        self._up_to_date: dict[str, bool] = {}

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

    def public_files(self, output: Output) -> list[Path]:
        return output.files(OUT / output.dirname())

    def is_up_to_date(self, output: Output) -> bool:
        """True when the finished files in ``fonts/`` can be used as they are."""
        if output.name not in self._up_to_date:
            deps = [self.get(dep) for dep in output.deps()]
            inputs = [
                *output.inputs(),
                *(f for dep in deps for f in self.public_files(dep)),
            ]
            current = self.cache.valid(
                output.name, self.key(output), self.public_files(output), inputs
            )
            # A finished upstream output that is itself stale makes this one stale.
            self._up_to_date[output.name] = current and all(
                self.is_up_to_date(dep)
                for dep in deps
                if all(f.is_file() for f in self.public_files(dep))
            )
        return self._up_to_date[output.name]

    def stale(self) -> list[Output]:
        """What has to be built, with what each output is made from before it."""
        stale: list[Output] = []
        for output in self.wanted():
            self._add_if_stale(output, stale)
            if output not in stale:
                logger.info("Reuse cached %s outputs", output.name)
        # Outputs that gftools compiles together must not be split up by the others.
        return sorted(stale, key=attrgetter("builds_first"), reverse=True)

    def _add_if_stale(self, output: Output, stale: list[Output]) -> None:
        if output in stale or self.is_up_to_date(output):
            return
        for dep in output.deps():
            self._add_if_stale(self.get(dep), stale)
        stale.append(output)

    def layout(self, stale: list[Output]) -> Layout:
        """Directory of every output used in this run.

        Outputs that nobody asked for but others need are built in a private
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
