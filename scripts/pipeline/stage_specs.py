from __future__ import annotations

from dataclasses import dataclass

from scripts.utils.logging import TaskName


@dataclass(frozen=True, slots=True)
class StageSpec:
    """Static facts about a non-CJK stage, shared by planning, caching and builds."""

    output_attr: str
    """`BuildRuntimeContext` attribute that holds the stage output directory."""
    label: str
    """Public directory name, also used in log messages."""
    extension: str
    task: TaskName
    private_when_unrequested: bool = False
    """Build into `fonts/temp/internal/<label>` when only a downstream stage needs it."""


STAGE_SPECS: dict[str, StageSpec] = {
    "variable": StageSpec(
        "output_variable", "Variable", ".ttf", TaskName.VARIABLE, True
    ),
    "ttf": StageSpec("output_ttf", "TTF", ".ttf", TaskName.TTF, True),
    "otf": StageSpec("output_otf", "OTF", ".otf", TaskName.OTF),
    "ttf-autohint": StageSpec(
        "output_ttf_hinted", "TTF-AutoHint", ".ttf", TaskName.TTF_AUTOHINT, True
    ),
    "woff2": StageSpec("output_woff2", "Woff2", ".woff2", TaskName.WOFF2),
    "nf": StageSpec("output_nf", "NF", ".ttf", TaskName.NERD_FONT),
    "nf-variable": StageSpec(
        "output_nf_variable", "Variable-NF", ".ttf", TaskName.NERD_FONT
    ),
}

__all__ = ["STAGE_SPECS", "StageSpec"]
