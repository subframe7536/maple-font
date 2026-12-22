# Maple Build Pipeline

[`orchestrator.py`](orchestrator.py) coordinates stage selection, cache transitions, cleanup, and archiving using [`plan.py`](plan.py) (`BuildPlan`), [`artifacts.py`](artifacts.py), and [`reporting.py`](reporting.py). Base and derived execution is split across [`sources.py`](sources.py) (Designspace/UFO preparation), [`compiler.py`](compiler.py) (official gftools builder), [`base.py`](base.py) (Variable/TTF/OTF normalization and Google Fonts adaptation), [`derived.py`](derived.py) (AutoHint and WOFF2), and [`qa.py`](qa.py) (FontBakery validation).

Read this document with [`scripts/README.md`](../README.md), which defines package ownership and output layout. Follow [`scripts/maintenance.md`](../maintenance.md) for source, generated-file, CJK, and release procedures.

## Reading the pipeline

1. [`plan.py`](plan.py) lists requested stages and dependency edges. For example, WOFF2 needs TTF.
2. [`session.py`](session.py) walks those edges until it finds a cache hit. `ExecutionPlan` carries the remaining base formats, AutoHint decision, runtime paths and reused stage names. A WOFF2 hit can skip TTF entirely.
3. [`stages/base.py`](stages/base.py) selects cached raw files before source preparation and restores them once the workspace is ready. [`stages/derived.py`](stages/derived.py) and [`stages/cjk.py`](stages/cjk.py) consume the same scheduling decisions.
4. For a cache miss, inspect [`cache/inputs.py`](cache/inputs.py) for shared source inputs, [`cache/identity.py`](cache/identity.py) for stage-specific keys and [`cache/manifest.py`](cache/manifest.py) for file validation. [`cache/tracker.py`](cache/tracker.py) records invalidations and completed outputs.

## Entry points and state

`main(args, version)` parses CLI arguments, resolves `ResolvedConfig`, creates a `BuildRuntimeContext`, and handles `--dry` before constructing a `BuildPlan`. For a normal build it constructs `MapleBuildPipeline` and calls `build()`.

| State                 | Owner               | Purpose                                                                                                                               |
| --------------------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `ResolvedConfig`      | `config/`           | Normalized user intent: explicit formats, styles, feature options, `--googlefonts`/`--qa`, Nerd Font options, CJK, and cache policy.  |
| `BuildRuntimeContext` | `config/runtime.py` | Filesystem paths, resolved vertical metrics, and mutable upstream-output flags.                                                       |
| `CJKBaseResolver`     | `cjk/resolver.py`   | Resolves and validates local/remote static or variable CJK bases before source rebuild fallback.                                      |
| `BuildPlan`           | `pipeline/plan.py`  | Pure derived stage policy: explicit formats, target styles, static base stage, Font Patcher choice, NF/CJK/QA/archive selection. `BuildSession.schedule()` picks public vs internal upstream dirs.            |
| Cache record          | `pipeline/cache/`   | Per-stage identities (`identity.py`), manifest I/O (`manifest.py`), and tracker (`tracker.py`) persisted in `fonts/build-cache.json`. |

`BuildPlan` is derived once for a normal build. Dry-run resolves and prints the config/runtime view, then returns without creating one. Local dry-run stdout has two labeled JSON objects, while CI stdout is only the resolved config JSON; warnings are logged to stderr.

## Normal call order

```mermaid
flowchart TD
    ENTRY["build.py"] --> MAIN["parse and resolve"]
    MAIN --> DRY{"--dry?"}
    DRY -->|yes| PRINT["print config/runtime and exit"]
    DRY -->|no| PLAN["construct BuildPlan"]
    PLAN --> ROOT["prepare output root"]
    ROOT --> SCHEDULE["schedule cache misses"]
    SCHEDULE --> SOURCES["prepare Designspace/UFO sources if needed"]
    SOURCES --> COMPILE["one gftools base build"]
    COMPILE --> BASE["post-process Variable/TTF/OTF"]
    BASE --> DERIVED["AutoHint and WOFF2"]
    DERIVED --> NF["Nerd Font stage"]
    NF --> CJK["CJK profile stages"]
    CJK --> CLEAN["save intermediates and clean fonts/temp"]
    CLEAN --> RECORD["write config and cache after success"]
    RECORD --> ARCHIVE{"--archive?"}
    ARCHIVE -->|yes| ZIP["archive selected files"]
    ARCHIVE -->|no| QA{"--qa?"}
    ZIP --> QA
    QA -->|yes| REPORT["write fonts/report.md"]
    QA -->|no| DONE["finish"]
    REPORT --> DONE
```

Preparation, compilation, post-processing and derived stages share an executor. Temporary workspaces under `fonts/temp/` are cleaned in `finally`, including on failure. QA runs after the executor closes.

## BuildPlan decisions

| Decision          | Rule                                                                                                                                                                     |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Target styles     | `least_styles` selects Regular, Bold, Italic, and BoldItalic; `debug` selects Regular and Italic; otherwise all styles are eligible.                                     |
| Requested formats | Explicit list from `BuildFormatId` (`variable`, `ttf`, `ttf-autohint`, `otf`, `woff2`) with no implicit `variable` or `ttf-autohint` emission. `--googlefonts` sets `variable,ttf,otf`. |
| Upstream staging  | Public outputs publish directly under `fonts/<Dir>/`. Unrequested upstream dependencies needed only by downstream stages build into `fonts/temp/internal/<Dir>/`.         |
| WOFF2             | Built only when `woff2` is requested and not in debug mode, reading static TTF from `ttf_source_dir` into `fonts/Woff2/`.                                                |
| Nerd Font         | Built when `nerd_font.enable` is true; debug resolution and `--googlefonts` disable it.                                                                                  |
| CJK mode          | `None` when no locale is selected or `--googlefonts` is enabled; otherwise the configured `static` or `variable` mode.                                                   |
| CJK profiles      | NF is selected when the NF stage is available and `with_nerd_font` is true; plain is added when NF is unavailable or `cjk-both` is enabled.                              |
| Google Fonts QA   | When `--qa` is enabled, runs FontBakery Google Fonts validation on built or cached Variable artifacts in `fonts/Variable/` and writes `fonts/report.md`.                    |
| Archive           | Controlled only by the resolved archive flag; it processes only validated or rebuilt files in the current plan.     |

## Stage contracts

### Base stages (`sources.py`, `compiler.py`, `base.py`)

`prepare_fontmake_sources` loads committed regular and italic Designspace/UFO sources (taking a canonical fast path directly on `sources/*.designspace` when no metrics, width, weight-mapping, or feature-freeze transforms apply), or builds transformed inputs under `fonts/temp/fontmake/`.

The official gftools builder compiles the requested Variable TTF, Static TTF and Static OTF from the staged sources. Static style filtering preserves the full variable family’s named instances. Maple does not generate recipes, inspect Ninja files, or cache interpolated UFOs. The finished binaries keep the provider’s dropout and STAT fixes and receive Maple-specific naming, aliases and CFF cleanup. `--googlefonts` selects the delivery preset; it does not switch compilers.

### Derived & QA stages (`derived.py`, `qa.py`)

AutoHint consumes static TTFs (from `fonts/TTF/` or `fonts/temp/internal/TTF/`) and writes `fonts/TTF-AutoHint/` (or `fonts/temp/internal/TTF-AutoHint/`). Its `build_mono_autohint()` defaults keep Windows compatibility enabled and set `fallback_scaling: true` so unclassified fallback glyphs do not reference unallocated blue-zone control values; explicit `ttfautohint_param` options take precedence. Final static CJK auto-hinting (`--cjk-hinted`, via `autohint_static_font_job()`) keeps its separate defaults (`no_info: true` plus `ttfautohint_param`). WOFF2 conversion reads static TTFs and writes `fonts/Woff2/`. `qa.py` validates Variable fonts against FontBakery's Google Fonts profile (excluding `family/win_ascent_and_descent`) and emits `fonts/report.md`.

### CJK stages (`stages/cjk.py`, `cjk/postprocess.py`, `cjk/variable.py`)

`BuildPlan.cjk_targets` maps stage names such as `cn-static` and `nf-cn-static` to their locale, output directory label and Nerd Font selection. The scheduler, cache and expected-path helpers share this mapping; the CJK stage hands each builder a config scoped to one entry plus the missing output locales. Profiles for a locale stay adjacent so they can share one base build. Static output goes to `fonts/<LOCALE>/` or a variant directory such as `fonts/NF-<LOCALE>/`, `fonts/NFMono-<LOCALE>/`, or `fonts/NFPropo-<LOCALE>/`; variable output uses the matching `Variable-*` directory. Release jobs publish the default NF profile only.

## Cache lifecycle and failure state

Caching is enabled by default. The scheduler walks from requested stages to their dependencies and stops at matching artifacts. Local file fingerprints use relative names, size and nanosecond modification time. Cache keys use the normalized configuration for that stage rather than the spelling of CLI arguments or the raw JSON file. Do not preserve timestamps when deliberately replacing local content with different bytes of the same size; use `--no-cache` after restoring such a backup. Published and downloaded CJK assets still require their configured SHA-256 checks.

A compiler cache entry holds a complete requested format and style set. It skips both source preparation and gftools on a hit. Derived products are reusable separately by their input fonts and stage-specific options, but only while their public outputs and manifest entries remain valid; the private cache holds compiler output only. Unrequested upstream formats are rebuilt into `fonts/temp/internal/` and contribute only their identity to downstream cache keys. Cache files are written atomically; a hit requires all expected files and matching signatures. An interrupted compile cannot publish a partial set. Only requested artifacts are archived. Temporary inputs used exclusively by derivatives live in `fonts/temp/internal/` and are cleaned in a `finally` block.

`--no-cache` builds from scratch instead of reusing old products. `--cleanup` removes the private cache after a successful build. The public build and cache records are written after the stages finish and before archiving or FontBakery.

The outer executor is shared by source preparation, Maple-specific postprocessing and derived work. Worker functions live at module scope for Windows process spawning. An inline executor is used when the pool size is one or when every requested stage is a cache hit. AutoHint, WOFF2 and Nerd Font run one after another; each one spreads its own jobs over the shared executor. Only `BuildDependencyError` is converted to a logged exit status by the CLI.
