from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def _run_gen_stat_with_stamp(argv: Sequence[str]) -> int:
    """Run gftools postprocess tool and touch the Ninja stamp file without a shell."""
    if (
        len(argv) < 4
        or argv[0] not in {"--gen-stat-stamp", "--gen-fvar-stamp"}
        or argv[2] != "--"
    ):
        raise SystemExit(
            "Usage: python -m scripts.pipeline.compiler.stat_stamp "
            "{--gen-stat-stamp|--gen-fvar-stamp} <stamp> -- <args>"
        )
    mode = argv[0]
    stamp_path = Path(argv[1])
    tool_args = list(argv[3:])
    if mode == "--gen-stat-stamp":
        from gftools.scripts import gen_stat

        old_argv = sys.argv
        sys.argv = ["gftools-gen-stat", *tool_args]
        try:
            gen_stat.main()
        finally:
            sys.argv = old_argv
    else:
        from gftools.scripts import gen_fvar_instances

        gen_fvar_instances.main(tool_args)
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text("", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_gen_stat_with_stamp(sys.argv[1:]))
