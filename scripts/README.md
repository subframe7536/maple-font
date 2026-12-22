# Maple Mono Build System

This directory implements `build.py` and `task.py`. The build pipeline is deterministic only when its source inputs, generated feature files, and resolved configuration are kept in sync, so use the ownership map below before changing an input or a stage. For source updates, CJK base maintenance, validation, and releases, follow [`maintenance.md`](maintenance.md).

## Start here

| Need                       | Entry point                                | What it does                                                                                                                   |
| -------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| Inspect the resolved build | `uv run build.py --dry`                    | Resolves configuration and prints the local config plus runtime context, without constructing a `BuildPlan` or building fonts. |
| Build release outputs      | `uv run build.py`                          | Runs the complete pipeline selected by the resolved configuration.                                                             |
| Build a focused format     | `uv run build.py --format ttf --debug`     | Selects a requested base format and the debug style/output policy.                                                             |
| Build CJK base assets      | `uv run task.py cjk --preset cn`           | Rebuilds the standalone CJK variable bases and variable archive/hash, then static bases unless `--vf-only` is set.              |
| Run a repository task      | `uv run task.py <name>`                    | Dispatches feature, designspace, Nerd Font, release, CJK, and publish workflows.                                             |
| Follow maintenance steps   | [`maintenance.md`](maintenance.md)         | Covers source updates, generated files, CJK base refreshes, validation, and release procedures.                                |
| Trace pipeline state       | [`pipeline/README.md`](pipeline/README.md) | Documents stage selection, cache transitions, failure state, and executor ownership.                                           |

`build.py` owns final outputs under `fonts/`. `task.py cjk` owns reusable CJK inputs under `sources/cjk/`; its cache is independent of
`fonts/build-cache.json`.

## Ownership map

For a build, follow [`config/resolver.py`](config/resolver.py) → [`pipeline/plan.py`](pipeline/plan.py) → [`pipeline/session.py`](pipeline/session.py) → [`pipeline/stages/`](pipeline/stages/). The resolver combines project settings and CLI options. The plan describes requested outputs and dependencies. The session checks the cache and selects work. Stage functions call the font builders.

For a maintenance task, start at [`task/__init__.py`](task/__init__.py). For example, `task.py designspace` uses [`convert.py`](task/designspace/convert.py) to read Glyphs exports, [`stabilize.py`](task/designspace/stabilize.py) to reconcile masters, and the [task entry point](task/designspace/__init__.py) to validate and install the generated sources.

| Area                   | Source of truth                                                    | Responsibility                                                                                                                               |
| ---------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Configuration          | `config/base.py`, `config/resolver.py`, `config/normalize.py` | Define the build model, load JSON and normalize values. |
| CLI and selection      | `config/cli.py`, `config/overrides.py`, `config/cjk.py` | Parse flags, apply overrides, check conflicts and resolve built-in or custom CJK entries. |
| Runtime decisions      | `config/runtime.py`                                                | Resolve output paths and runtime flags.                                                                                                      |
| CJK configuration      | `cjk/config/`, `cjk/cli.py`, `cjk/masters.py`, `cjk/paths.py` | Parse a CJK base definition, validate source masters and derive locale-specific paths. |
| CJK base resolution    | `cjk/resolver.py`, `cjk/assets.py`, `cjk/cache.py`                 | Resolve reusable bases with validated archive installation and static/variable/source fallback.                                              |
| Build orchestration    | [`pipeline/orchestrator.py`](pipeline/orchestrator.py), `pipeline/session.py` | Schedule stages, manage the executor and workspace, finalize records, archive and run QA. |
| Outputs and cache      | `pipeline/artifacts.py`, `pipeline/cache/` | Define expected output paths, compare inputs and snapshots, and persist the public cache record and the private compiler cache. |
| Base & derived builds  | `pipeline/{sources,compiler,base,derived}.py`, `pipeline/stage_specs.py` | Prepare Designspace/UFO sources, run the official gftools builder, apply Maple-specific metadata to its Variable/TTF/OTF products, and run AutoHint/WOFF2.  |
| Google Fonts QA        | `pipeline/qa.py`                                                   | Run FontBakery Google Fonts checks on validated Variable artifacts and emit `fonts/report.md`.                                               |
| Nerd Font              | `pipeline/nerd_fonts.py`, `font_ops/nerd_font.py`                  | Build from prebuilt Nerd Font assets or Font Patcher, then apply Maple naming and metrics.                                                  |
| CJK integration        | `pipeline/stages/cjk.py`, `pipeline/cjk/`, `cjk/` | Resolve CJK bases, merge them with Maple or NF fonts, and publish static or variable profiles. |
| Shared font operations | `font_ops/` (`designspace.py`, `variable.py`, etc.)                               | Keep Designspace prep, naming, hinting, metrics, glyph transforms, OpenType edits, merging, subsetting, and FontTools boundaries reusable.   |
| OpenType features      | `feature/`                                                         | Generate and apply rules; checked-in `.fea` files live under `sources/features/`.                                                            |
| Task adapters          | `task/` (`matrix.py`, etc.)                                        | Keep repository maintenance workflows (`nf`, `fea`, `designspace`, `release`, `cjk`, `publish`) and the release matrix separate from builds. |
| Infrastructure         | `utils/`                                                           | Provide filesystem, process, archive, download, logging, error, and version helpers.                                                         |

## Build lifecycle

1. **Resolve inputs.** `config.json` and CLI flags become `ResolvedConfig`, and normalization happens here rather than inside stages. `--googlefonts` selects the `variable,ttf,otf` delivery formats and disables Nerd Font, CJK, WOFF2, and AutoHint.
2. **Handle dry-run early.** `main()` resolves `ResolvedConfig` and `BuildRuntimeContext`, then prints and exits for `--dry`; it does not create `BuildPlan`. Local stdout contains labeled `resolved_config` and `runtime_context` JSON, while CI stdout contains only the resolved config JSON so it can be parsed directly. Warnings remain on stderr.
3. **Create the plan.** A normal build constructs `BuildPlan`, which maps explicit formats (`variable`, `ttf`, `ttf-autohint`, `otf`, `woff2`), target styles, Nerd Font, CJK profiles, QA, archive policy, the static base stage (`ttf` or `ttf-autohint`) and the Font Patcher choice once. `BuildSession.schedule()` later decides which unrequested upstream stages build into `fonts/temp/internal/...`.
4. **Prepare and compile base fonts.** `pipeline/sources.py` prepares Designspace/UFO sources (using committed canonical sources directly when no custom transform is needed); `pipeline/compiler.py` and `pipeline/base.py` compile and post-process only requested or internally required formats.
5. **Build derived outputs.** `stages/derived.py` coordinates AutoHint, WOFF2 and Nerd Font outputs. `stages/cjk.py` groups missing profiles by locale.
6. **Finalize.** Save reusable intermediates, clean `fonts/temp/` in `finally`, then write completed stage records. Optional archiving includes only validated or rebuilt files from this plan. Finally, `--qa` checks Variable fonts and writes `fonts/report.md`.

## Output layout

| Output                        | Produced by                             | Reused by                                                    |
| ----------------------------- | --------------------------------------- | ------------------------------------------------------------ |
| `fonts/Variable/`             | Base Variable stage                     | Variable consumers, `--qa`, and CJK variable merges.         |
| `fonts/Variable-NF/`          | Default variable Nerd Font stage        | Base variable fonts with Nerd Font glyphs.                   |
| `fonts/NFMono/`, `fonts/NFPropo/` | Fixed/proportional NF stages         | Custom static NF variants; release jobs publish unhinted packages from both directories. |
| `fonts/Variable-NFMono/`, `fonts/Variable-NFPropo/` | Custom variable NF stages | Local Mono/Propo variable builds; these variants are not published. |
| `fonts/TTF/`, `fonts/OTF/`    | Base static stages                      | AutoHint, WOFF2, Nerd Font, CJK static merges, and archives. |
| `fonts/TTF-AutoHint/`         | AutoHint stage                          | Nerd Font and hinted CJK static merges.                      |
| `fonts/Woff2/`                | WOFF2 conversion stage                  | Web distribution and archives.                               |
| `fonts/NF/`                   | Nerd Font stage                         | NF-CJK static or variable merges.                            |
| `fonts/<LOCALE>/`             | Plain CJK integration stage             | Release archives and downstream consumers.                   |
| `fonts/NF-<LOCALE>/`          | Default NF-CJK integration stage        | Release archives and downstream consumers.                   |
| `fonts/NFMono-<LOCALE>/`, `fonts/NFPropo-<LOCALE>/` | Custom NF-CJK integration stages | Local Mono/Propo CJK builds; these variants are not published. |
| `fonts/Variable-<LOCALE>/`    | Plain CJK variable stage                | Release archives and downstream consumers.                   |
| `fonts/Variable-NF-<LOCALE>/` | Default NF-CJK variable stage           | Release archives and downstream consumers.                   |
| `fonts/Variable-NFMono-<LOCALE>/`, `fonts/Variable-NFPropo-<LOCALE>/` | Custom NF-CJK variable stages | Local Mono/Propo CJK variable builds; these variants are not published. |
| `fonts/report.md`             | `--qa` stage (`pipeline/qa.py`)         | FontBakery Google Fonts validation report.                   |
| `fonts/build-config.json`     | Build start and successful finalization | Reproducing the resolved build inputs.                       |
| `fonts/build-cache.json`      | Invalidation and successful stage finalization | Independent stage reuse on the next cached build. |

Everything under `fonts/` is generated output. Change sources, configuration, or generators instead of editing generated files by hand.

## Cache contract

The main cache is enabled by default and lives at `fonts/build-cache.json`. A cache hit requires the recorded stage identity, exact expected output paths, file size and nanosecond modification time to match. A stage miss invalidates that stage's record before rebuilding while preserving untouched valid stage records (so switching `--format` or adding CJK profiles does not discard valid cached stages).

Stage identities capture the related resolved configuration, target styles, regular and italic Designspace/UFO inputs, generated feature files and includes, a content digest of the relevant build-logic sources (compile and post-processing sources are digested separately), key tool versions (`fonttools`, `ufo2ft`, `gftools`, `fontmake`, `ttfautohint`), Nerd Font/CJK base asset timestamps, and upstream stage identities. `qa` does not affect build artifact cache identities, allowing `--qa` to reuse valid Variable outputs and still run QA checks.

The same manifest tracks CJK bases under `sources/cjk/` by locale and format. `build.py --no-cache` bypasses previous stage records while allowing verified preset assets. `cjk.clean_cache` forces source generation for the selected entry. See the [CJK resolution order](cjk/README.md#source-and-fallback-order) for digest recovery and download policy.
