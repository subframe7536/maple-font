# Maple Build Pipeline

[`orchestrator.py`](orchestrator.py) coordinates stage selection, cache transitions, cleanup, and archiving using [`plan.py`](plan.py) (`BuildPlan`), [`artifacts.py`](artifacts.py), and [`reporting.py`](reporting.py). Base and derived execution is split across [`sources.py`](sources.py) (Designspace/UFO preparation), [`compile.py`](compile.py) and `compiler/` (gftools recipes and Ninja orchestration), [`base.py`](base.py) (Variable/TTF/OTF normalization and Google Fonts adaptation), [`derived.py`](derived.py) (AutoHint and WOFF2), and [`qa.py`](qa.py) (FontBakery validation).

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
| `BuildPlan`           | `pipeline/plan.py`  | Pure derived stage policy: explicit formats, target styles, public vs internal upstream dirs, NF/CJK/QA/archive selection.            |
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
    ROOT --> CONFIG["write build-config.json"]
    CONFIG --> SCHEDULE["schedule cache misses"]
    SCHEDULE --> SOURCES["prepare Designspace/UFO sources if needed"]
    SOURCES --> COMPILE["compile needed gftools recipes"]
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

### Base stages (`sources.py`, `compile.py`, `base.py`)

`prepare_fontmake_sources` loads committed regular and italic Designspace/UFO sources (taking a canonical fast path directly on `sources/*.designspace` when no metrics, width, weight-mapping, or feature-freeze transforms apply), or builds transformed inputs under `fonts/temp/fontmake/`.

`compile_fontmake_formats` submits only the Variable, TTF, and/or OTF gftools recipes needed by `BuildPlan`, using Google Fonts production naming and component flattening when `--googlefonts` is active. `base.py` normalizes metadata, names, aliases, width verification, and (for `--googlefonts`) dropout control, `head.fontRevision`, variable `name` IDs, and `STAT` before publishing outputs to public or internal directories. Worker functions stay at module scope so process executors can pickle them.

### Derived & QA stages (`derived.py`, `qa.py`)

AutoHint consumes static TTFs (from `fonts/TTF/` or `fonts/temp/internal/TTF/`) and writes `fonts/TTF-AutoHint/` (or `fonts/temp/internal/TTF-AutoHint/`). Its `build_mono_autohint()` defaults keep Windows compatibility enabled and set `fallback_scaling: true` so unclassified fallback glyphs do not reference unallocated blue-zone control values; explicit `ttfautohint_param` options take precedence. Final static CJK auto-hinting (`--cjk-hinted`, via `autohint_static_font_job()`) keeps its separate defaults (`no_info: true` plus `ttfautohint_param`). WOFF2 conversion reads static TTFs and writes `fonts/Woff2/`. `qa.py` validates Variable fonts against FontBakery's Google Fonts profile (excluding `family/win_ascent_and_descent`) and emits `fonts/report.md`.

### CJK stages (`stages/cjk.py`, `cjk/static.py`, `cjk/variable.py`)

`BuildPlan.cjk_targets` maps stage names such as `cn-static` and `nf-cn-static` to their locale, output directory label and Nerd Font selection. The scheduler, cache and builders share this mapping. Profiles for a locale stay adjacent so they can share one base build. Static output goes to `fonts/<LOCALE>/` or a variant directory such as `fonts/NF-<LOCALE>/`, `fonts/NFMono-<LOCALE>/`, or `fonts/NFPropo-<LOCALE>/`; variable output uses the matching `Variable-*` directory. Release jobs publish the default NF profile only.

## Cache lifecycle and failure state

Caching is enabled by default. `prepare_output_root` reads `fonts/build-cache.json` and preserves existing output files and valid stage records. It validates each stage using the recorded identity, exact relative output list, file existence, modification time, size and SHA-256 digest. Before rebuilding any missed stage, the pipeline removes that stage's stale record so partial failures cannot leave stale hits while untouched valid stage records remain reusable.

Each requested stage is validated after its task log section starts, then reports `Cache hit` or `Cache miss` (`missing-cache-record`, `build-identity-mismatch`, `stage-identity-mismatch`, etc.).

With `--no-cache`, existing public output directories are cleared before the build. In all builds, `fonts/temp/` (including `fonts/temp/internal/...` and `fonts/temp/fontmake/`) is cleaned in `finally`.

`build-config.json` is written before work starts and rewritten by successful finalization. The tracker persists invalidations before rebuilding. `write_build_record()` records successful outputs before archiving and QA. A failed compilation can leave the attempted configuration on disk with the invalidated stages absent from `build-cache.json`.

Stage identities record the related resolved configuration, target styles, regular and italic Designspace/UFO files, generated feature files and includes, relevant transform/compiler module sources, key tool versions (`fonttools`, `ufo2ft`, `gftools`, `fontmake`, `ttfautohint`), Nerd Font/CJK base assets, and upstream stage identities. `qa` is excluded from build artifact cache identities so `--qa` validates cached Variable artifacts without triggering recompilation.

## Executor and exception boundaries

The default static recipe persists interpolated UFO JSON under `fonts/.cache/instances/{regular,italic}/`. Each branch validates individual instances against a shared source snapshot and interpolation arguments. Hits enter the recipe as UFO sources; misses run `instantiateUfo` and are saved after Ninja succeeds. Subset builds retain other valid instances. `--no-cache` bypasses reuse and `--cleanup` removes private caches. The official Google Fonts provider manages its own graph and does not use this instance store.

Private raw font snapshots exclude final version metadata, codepoint aliases, legacy Thin weight handling and post-processing modules. Instance snapshots additionally exclude production naming and compiler recipe modules. Both layers still track source preparation, features, Designspace/UFO timestamps and tool versions. Changes to either source branch currently invalidate both branches.

Worker functions and job dataclasses stay at module scope so process spawning can pickle them. Pool size one uses `SynchronousExecutor`; larger pools use the process executor with thread fallback. Temporary workspaces are cleaned in `finally` blocks, while domain exceptions propagate so callers and tests can identify the failing stage. Only `BuildDependencyError` is converted by `main()` to a logged exit status.

The scheduler walks `BuildPlan.dependencies` from requested outputs and stops at validated hits. Cache keys follow the same edges. A change to an AutoHint option therefore leaves plain TTF and WOFF2 reusable. Logs identify changed input groups and dependency keys. Private intermediates have separate snapshots under `fonts/.cache/<stage>/` and can be restored for later builds. The public manifest and ZIP files include only public outputs.

The manifest stores shared inputs once under `base`, using the same resolved configuration as `build-config.json`. Stage records store local options, dependency keys and output paths mapped to file signatures (nanosecond modification time, size and SHA-256). Source trees include relative file names and signatures so edits with preserved timestamps invalidate dependent stages. An incompatible manifest is discarded as a whole. There is no manual cache version.

For a downstream-only request such as WOFF2, the scheduler first validates the public TTF files. On a hit it reads them in place without adding them to the archive. Otherwise it restores or builds TTF under `fonts/temp/internal/` and preserves any public record for a different style selection.

The default compiler runs a private gftools Builder recipe per source and shares each interpolated UFO between TTF and OTF when both formats need compilation. Each variable graph uses one worker and retains all named instances. Static Ninja graphs split the remaining worker budget even for a single requested format, with at least one worker per active graph. The outer executor limits concurrent graphs.
