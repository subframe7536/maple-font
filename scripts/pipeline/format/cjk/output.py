"""What every CJK output has in common, whether static or variable."""

from __future__ import annotations

import time
from abc import abstractmethod
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from scripts.cjk.config.parser import serialize_cjk_build_config
from scripts.pipeline.format.cjk.base import CJKBaseState, resolve_cjk_base_state
from scripts.pipeline.output import Output
from scripts.pipeline.paths import SRC, styles
from scripts.utils.logging import TaskName, log_task, log_task_complete

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.pipeline.cache import BuildCache
    from scripts.pipeline.format.cjk.base import CJKDigestMemo
    from scripts.pipeline.output import Layout


class CJKOutput(Output):
    """Maple (or Maple Nerd Font) merged with the CJK base of one locale.

    A locale produces up to two outputs: a Nerd Font one (``nf=True``) and a
    plain one. Names look like ``nf-cn-static`` and ``cn-variable``.
    """

    mode: ClassVar[Literal["static", "variable"]]
    prune_pattern = "*.ttf"

    def __init__(
        self,
        cfg: ResolvedConfig,
        entry: ResolvedCJKBuildEntry,
        locale: str,
        *,
        nf: bool,
    ) -> None:
        super().__init__(cfg)
        self.entry = entry
        self.locale = locale  # directory label, e.g. "CN" or "NF-CN"
        self.nf = nf
        self.name = f"{locale.lower()}-{self.mode}"
        self.cache: BuildCache | None = None
        self.memo: CJKDigestMemo | None = None

    @property
    def is_nf_propo(self) -> bool:
        return self.nf and self.cfg.get_nf_suffix() == "Propo"

    def prefix(self) -> str:
        """File name prefix shared by every font of this output."""
        cfg = self.cfg
        prefix = f"{cfg.family_name_compact}-"
        if self.nf:
            prefix += f"{cfg.get_nf_variant().symbol}-"
        return prefix + self.entry.locale_name

    def base_state(self, cache: BuildCache | None = None) -> CJKBaseState:
        """Current upstream CJK base identity and readiness."""
        active = self.cache if cache is None else cache
        required = styles(self.cfg) if self.mode == "static" else ()
        return resolve_cjk_base_state(
            self.entry, self.mode, required, active, self.memo
        )

    def key(self) -> dict[str, Any]:
        cfg = self.cfg
        config = self.entry.build_config
        options = self.entry.common_options
        return {
            "entry": serialize_cjk_build_config(config),
            "base": self.base_state().identity,
            "naming": asdict(config.naming),
            "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
            "common_options": {
                name: value
                for name, value in options.to_dict().items()
                if name != "clean_cache"
            },
            "locale": self.locale,
            "mode": self.mode,
            "narrow_width": cfg.glyph_width_cn_narrow if options.narrow else None,
            "nerd_font": cfg.nerd_font.to_dict(include_enable=False)
            if self.nf
            else None,
            "apply_fea_file": cfg.apply_fea_file,
            "version": cfg.version_str,
            "beta": cfg.beta,
        }

    def inputs(self) -> list[Path]:
        config = self.entry.build_config
        return [config.output.dir, config.feature_font_path, SRC / "features"]

    def force_rebuild(self) -> bool:
        return self.entry.common_options.clean_cache

    @property
    def group(self) -> type[Output]:
        return CJKOutput

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        CJKOutput.postprocess_all([self], layout, executor)

    @classmethod
    def postprocess_all(
        cls, outputs: list[Output], layout: Layout, executor: Executor
    ) -> None:
        """Build the outputs of each locale together, so they share one CJK base."""
        by_locale: dict[str, list[CJKOutput]] = {}
        for output in outputs:
            if isinstance(output, CJKOutput):
                by_locale.setdefault(output.entry.locale_name, []).append(output)

        for locale_outputs in by_locale.values():
            first = locale_outputs[0]
            started_at = time.monotonic()
            log_task(TaskName.CJK, task_label=first.entry.locale_name.lower()).info(
                "Build CJK %s outputs (%s)",
                first.mode,
                ", ".join(output.locale for output in locale_outputs),
                extra={"force_separator": True},
            )
            # Only this locale takes part in the merge.
            cfg = replace(first.cfg, cjk=replace(first.cfg.cjk, entries=[first.entry]))
            count = first.merge_locale(cfg, layout, executor, locale_outputs)
            log_task_complete(started_at, f"{count} fonts")

    @classmethod
    @abstractmethod
    def merge_locale(
        cls,
        cfg: ResolvedConfig,
        layout: Layout,
        executor: Executor,
        outputs: list[CJKOutput],
    ) -> int:
        """Merge one locale's CJK base into each output. Returns the font count."""
