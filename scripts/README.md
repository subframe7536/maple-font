# Maple Mono Build System

This directory implements `build.py` and `task.py`. The build pipeline is deterministic only when its source inputs, generated feature files, and resolved configuration are kept in sync, so use the ownership map below before changing an input or a stage. For source updates, CJK base maintenance, validation, and releases, follow [`maintenance.md`](maintenance.md).

## Start here

| Need                       | Entry point                                | What it does                                                                                                                   |
| -------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| Inspect the resolved build | `uv run build.py --dry`                    | Resolves configuration and prints it, without building fonts. |
| Build release outputs      | `uv run build.py`                          | Runs the complete pipeline selected by the resolved configuration.                                                             |
| Build a focused format     | `uv run build.py --format ttf --debug`     | Selects a requested base format and the debug style/output policy.                                                             |
| Build CJK base assets      | `uv run task.py cjk --preset cn`           | Rebuilds the standalone CJK variable bases and variable archive/hash, then static bases unless `--vf-only` is set.              |
| Run a repository task      | `uv run task.py <name>`                    | Dispatches feature, designspace, Nerd Font, release, CJK, and publish workflows.                                             |
| Follow maintenance steps   | [`maintenance.md`](maintenance.md)         | Covers source updates, generated files, CJK base refreshes, validation, and release procedures.                                |
| Trace the build            | [`pipeline/README.md`](pipeline/README.md) | Documents how outputs are chosen, skipped and built, and how the cache decides.                                                |

`build.py` owns final outputs under `fonts/`. `task.py cjk` owns reusable CJK inputs under `sources/cjk/`; its cache is independent of
`fonts/build-cache.json`.

## Ownership map

For a build, follow [`config/resolver.py`](config/resolver.py) → [`pipeline/main.py`](pipeline/main.py). The resolver combines project settings and CLI options into one `ResolvedConfig`. `main()` turns it into a list of outputs, skips the ones that are up to date and builds the rest. Related outputs share modules under [`pipeline/format/`](pipeline/format/).

For a maintenance task, start at [`task/__init__.py`](task/__init__.py). For example, `task.py designspace` uses [`convert.py`](task/designspace/convert.py) to read Glyphs exports, [`stabilize.py`](task/designspace/stabilize.py) to reconcile masters, and the [task entry point](task/designspace/__init__.py) to validate and install the generated sources.

| Area                   | Source of truth                                                    | Responsibility                                                                                                                               |
| ---------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Configuration          | `config/base.py`, `config/resolver.py`, `config/normalize.py` | Define the build model, load JSON and normalize values. |
| CLI and selection      | `config/cli/args.py`, `config/cli/overrides.py`, `config/cjk.py` | Parse flags, apply CLI overrides, check conflicts and resolve built-in or custom CJK entries. |
| CJK configuration      | `cjk/config/`, `cjk/cli.py`, `cjk/masters.py`, `cjk/paths.py` | Parse a CJK base definition, validate source masters and derive locale-specific paths. |
| CJK base resolution    | `pipeline/format/cjk/base.py`, `cjk/assets.py`, `cjk/archive.py`   | Resolve reusable bases with validated archive installation, content-based local reuse, and static/variable/source fallback.                  |
| Build flow             | [`pipeline/main.py`](pipeline/main.py), `pipeline/selection.py`, `pipeline/command.py` | `run_build()` lists the steps; `OutputPlanner` chooses what to build; `run_command()` handles arguments, logging and failures. |
| Cache                  | `pipeline/cache.py`, `utils/files.py`                              | `BuildCache`, `CompileCache`, and `InstanceUfoCache`: make-style freshness from config keys and modification times. |
| Output types           | `pipeline/output.py`, `pipeline/paths.py`, `pipeline/format/` | One `Output` subclass per type, grouped by shared inputs. |
| Google Fonts QA        | `pipeline/finish.py`                                                   | Run Fontspector Google Fonts checks on validated Variable artifacts and emit `fonts/report.md`.                                               |
| gftools and post-processing | `pipeline/compiler/`, `pipeline/format/compiled_base.py` | Preprocess sources (`sources.py`), compile with gftools once (`gftools.py`) for Variable, TTF and OTF, then postprocess with Maple metadata. |
| Nerd Font glyphs       | `pipeline/format/nerd_font/`, `font_ops/nerd_font.py`              | `source.py` gets glyphs from a prebuilt base or FontPatcher. |
| CJK integration        | `pipeline/format/cjk/`, `cjk/`                                     | `pipeline/format/cjk/` supports merging bases into Maple or NF fonts; `cjk/` builds and resolves the bases. |
| Shared font operations | `font_ops/` (`designspace.py`, `variable.py`, etc.)                               | Keep Designspace prep, naming, hinting, metrics, glyph transforms, OpenType edits, merging, subsetting, and FontTools boundaries reusable; dispatches NF/CJK kernels to `maple_font_native` when available. |
| OpenType features      | `feature/`                                                         | Generate and apply rules; checked-in `.fea` files and `metadata.json` live under `sources/features/`.                                                            |
| Task adapters          | `task/` (`matrix.py`, etc.)                                        | Keep repository maintenance workflows (`nf`, `fea`, `designspace`, `release`, `cjk`, `publish`) and the release matrix separate from builds. |
| Infrastructure         | `utils/` (`native.py`, etc.)                                       | Provide filesystem, process, archive, download, logging, error, version, and on-demand `build-font-wheel` native accelerator loading (`MAPLE_NO_NATIVE=1` disables). |
| Rust & website         | `../crates/`, `../website/`                                        | Shared `fontoxide` patching/CJK workspace (`crates/README.md`) and SolidJS + WASM `/playground` site built with `--base=/maple-font/`. |

## Build lifecycle

1. **Resolve inputs.** `config.json` and CLI flags become `ResolvedConfig`, and normalization happens here rather than inside builders. `--googlefonts` ignores local font settings and builds only the checked-in `sources/config.yaml` recipe. `--dry` prints the config and exits.
2. **Choose outputs.** `OutputPlanner.wanted()` lists what the config asks for. Anything that is already up to date is skipped; anything missing pulls in the outputs it is made from.
3. **Compile and postprocess.** Stale files are first pruned from the requested directories. Variable, TTF and OTF come from one gftools run, then each is named and tidied. AutoHint, WOFF2 and Nerd Font follow in dependency order, then CJK per locale.
4. **Finish.** Remove `fonts/.cache/temp/`, write `fonts/build-config.json` and `fonts/build-cache.json`, then archive (`--archive`) and run Fontspector (`--qa`).

## Output layout

| Output                        | Built by                                | Read by                                                      |
| ----------------------------- | --------------------------------------- | ------------------------------------------------------------ |
| `fonts/Variable/`             | `pipeline/format/variable.py`                  | `--qa`, variable Nerd Font and CJK variable merges.          |
| `fonts/TTF/`, `fonts/OTF/`    | `pipeline/format/ttf.py`, `pipeline/format/otf.py` | AutoHint, WOFF2, Nerd Font, CJK static merges, and archives. |
| `fonts/TTF-AutoHint/`         | `pipeline/format/ttf_autohint.py`              | Nerd Font and hinted CJK static merges.                      |
| `fonts/Woff2/`                | `pipeline/format/woff2.py`                     | Web distribution and archives.                               |
| `fonts/NF/`, `fonts/NFMono/`, `fonts/NFPropo/` | `pipeline/format/nerd_font/static.py` | NF-CJK static merges. Release jobs publish the default and unhinted packages. |
| `fonts/Variable-NF/`, `fonts/Variable-NFMono/`, `fonts/Variable-NFPropo/` | `pipeline/format/nerd_font/variable.py` | NF-CJK variable merges. Only the default one is published. |
| `fonts/<LOCALE>/`, `fonts/NF-<LOCALE>/` | `pipeline/format/cjk/static.py`      | Release archives and downstream consumers.                   |
| `fonts/NFMono-<LOCALE>/`, `fonts/NFPropo-<LOCALE>/` | `pipeline/format/cjk/static.py` | Local Mono/Propo CJK builds; these variants are not published. |
| `fonts/Variable-<LOCALE>/`, `fonts/Variable-NF-<LOCALE>/` | `pipeline/format/cjk/variable.py` | Release archives and downstream consumers. |
| `fonts/Variable-NFMono-<LOCALE>/`, `fonts/Variable-NFPropo-<LOCALE>/` | `pipeline/format/cjk/variable.py` | Local Mono/Propo CJK variable builds; these variants are not published. |
| `fonts/report.md`             | `pipeline/finish.py` (`--qa`)               | Fontspector Google Fonts validation report.                  |
| `fonts/build-config.json`     | `pipeline/main.py`                      | Reproducing the resolved build inputs.                       |
| `fonts/build-cache.json`      | `pipeline/cache.py`                     | Config keys that decide reuse on the next cached build.      |
| `fonts/.cache/`               | `pipeline/cache.py`, `pipeline/paths.py` | Raw gftools output (`gftools/`), instantiated UFO JSONs (`instance-ufos/`), build temp files (`temp/`), and test scratch space (`tests/`). |

Everything under `fonts/` is generated output. Change sources, configuration, or generators instead of editing generated files by hand.

## Cache contract

The cache works like `make` and is meant for one person rebuilding locally. An output is reused when its recorded config key matches, its files exist, and they are newer than their inputs and the code under `scripts/`. Only modification times are compared, never file contents. Raw gftools output is cached separately in `fonts/.cache/` so a post-processing change does not recompile. See [`pipeline/README.md`](pipeline/README.md) for the exact rules.

CJK bases under `sources/cjk/` follow the same idea: a base is reused when it matches its published digest or is newer than the files it was made from. `build.py --no-cache` deletes `fonts/` first; `cjk.clean_cache` forces source generation for the selected entry. See the [CJK resolution order](cjk/README.md#source-and-fallback-order).
