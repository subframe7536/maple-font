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

| Area                   | Source of truth                                                    | Responsibility                                                                                                                               |
| ---------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Configuration          | `config/base.py`, `config/resolver.py`, `config/cli.py`            | Parse JSON and CLI values, normalize defaults, validate selections (including `--googlefonts` and `--qa`), and derive the resolved build model. |
| Runtime decisions      | `config/runtime.py`                                                | Resolve output paths and runtime flags.                                                                                                      |
| CJK configuration      | `cjk/config.py`, `cjk/cli.py`, `cjk/masters.py`, `cjk/paths.py`    | Parse CJK JSON and CLI inputs, validate source masters, and derive locale-specific paths.                                                    |
| CJK base resolution    | `cjk/resolver.py`, `cjk/assets.py`, `cjk/cache.py`                 | Resolve reusable bases with validated archive installation and static/variable/source fallback.                                              |
| Build orchestration    | [`pipeline/orchestrator.py`](pipeline/orchestrator.py), `pipeline/plan.py` | Derive explicit `BuildPlan` stage policy, stage dependencies, internal workspace paths, cache state, and archives.                        |
| Base & derived builds  | `pipeline/{sources,compile,base,derived}.py`                       | Prepare Designspace/UFO sources, compile Fontmake branches, post-process Variable/TTF/OTF (and Google Fonts rules), and run AutoHint/WOFF2.  |
| Google Fonts QA        | `pipeline/qa.py`                                                   | Run FontBakery Google Fonts checks on validated Variable artifacts and emit `fonts/report.md`.                                               |
| Nerd Font              | `pipeline/nerd_fonts.py`, `font_ops/nerd_font.py`                  | Build from prebuilt Nerd Font assets or Font Patcher, then apply Maple naming and metrics.                                                  |
| CJK integration        | `pipeline/cjk_outputs.py`, `cjk/`                                  | Resolve CJK bases, merge them with Maple or NF fonts, and publish static or variable profiles.                                               |
| Shared font operations | `font_ops/` (`designspace.py`, etc.)                               | Keep Designspace prep, naming, hinting, metrics, glyph transforms, OpenType edits, merging, subsetting, and FontTools boundaries reusable.   |
| OpenType features      | `feature/`                                                         | Generate and apply rules; checked-in `.fea` files live under `sources/features/`.                                                            |
| Task adapters          | `task/` (`matrix.py`, etc.)                                        | Keep repository maintenance workflows (`nf`, `fea`, `designspace`, `release`, `cjk`, `publish`) and the release matrix separate from builds. |
| Infrastructure         | `utils/`                                                           | Provide filesystem, process, archive, download, logging, error, and version helpers.                                                         |

## Build lifecycle

1. **Resolve inputs.** `config.json` and CLI flags become `ResolvedConfig`, and normalization happens here rather than inside stages. `--googlefonts` selects `variable,ttf,otf` with Google Fonts normalization and disables Nerd Font, CJK, WOFF2, and AutoHint.
2. **Handle dry-run early.** `main()` resolves `ResolvedConfig` and `BuildRuntimeContext`, then prints and exits for `--dry`; it does not create `BuildPlan`. Local stdout contains labeled `resolved_config` and `runtime_context` JSON, while CI stdout contains only the resolved config JSON so it can be parsed directly. Warnings remain on stderr.
3. **Create the plan.** A normal build constructs `BuildPlan`, which maps explicit formats (`variable`, `ttf`, `ttf-autohint`, `otf`, `woff2`), target styles, Nerd Font, CJK profiles, internal-only upstream dependencies (`fonts/temp/internal/...`), QA, and archive policy once.
4. **Prepare and compile base fonts.** `pipeline/sources.py` prepares Designspace/UFO sources (using committed canonical sources directly when no custom transform is needed); `pipeline/compile.py` and `pipeline/base.py` compile and post-process only requested or internally required formats.
5. **Build derived outputs & QA.** `pipeline/derived.py` produces AutoHint and WOFF2. Nerd Font and CJK stages consume only the public or internal paths selected by `BuildPlan`. When `--qa` is enabled, `pipeline/qa.py` validates built or cached Variable fonts and writes `fonts/report.md`.
6. **Finalize.** Unrequested internal upstream artifacts under `fonts/temp/` are deleted in `finally`, while requested output directories remain untouched. `build-config.json` is written before work starts and rewritten on completion; `build-cache.json` refreshes only after full pipeline success. If `--archive` is enabled, every non-JSON/non-report output directory that exists at archive time is archived.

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
| `fonts/build-cache.json`      | Successful finalization only            | Independent stage reuse on the next cached build.            |

Everything under `fonts/` is generated output. Change sources, configuration, or generators instead of editing generated files by hand.

## Cache contract

The main cache is opt-in and lives at `fonts/build-cache.json` (`CACHE_SCHEMA = 4`). A cache hit requires the recorded stage identity, exact expected output paths, file existence, and file digest to match. A stage miss invalidates that stage's record before rebuilding while preserving untouched valid stage records (so switching `--format` or adding CJK profiles does not discard valid cached stages).

Stage identities capture the related resolved configuration, target styles, regular and italic Designspace/UFO inputs, generated feature files and includes, relevant transform/compiler module fingerprints, key tool versions (`fonttools`, `ufo2ft`, `fontmake`, `ttfautohint`), Nerd Font/CJK base asset fingerprints, and upstream stage identities. `qa` does not affect build artifact cache identities, allowing `--qa --cache` to reuse valid Variable outputs and still run QA checks.

The CJK base cache under `sources/cjk/` is separate. `build.py --cache` controls final outputs under `fonts/`; `cjk.clean_cache` controls reuse of CJK variable or source fallback work, but it does not delete files and does not bypass a valid static directory digest.
