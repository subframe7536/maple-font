# Maple Build Pipeline

[`main.py`](main.py) `main()` is the whole build, written as the steps a person would list:

```python
def run_build(cfg):
    started = announce_build(cfg)
    if not cfg.cache:
        clear_build_outputs()

    cache = BuildCache(cfg)
    outputs = OutputPlanner(cfg, cache)
    wanted = outputs.wanted()  # what the config asks for
    stale = outputs.stale()  # what is missing or out of date, plus what it needs
    layout = outputs.layout(stale)  # where each of them lives in this run

    invalidate_overwritten_outputs(cache, stale, wanted)
    try:
        compile_and_postprocess(cfg, stale, layout)
    finally:
        clear_temporary_build_files()

    prune_unowned_output_files(wanted, layout)
    save_build_state(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)
```

`main()` calls `run_command(run_build, ...)` from [`command.py`](command.py): it parses arguments, applies `--debug` to logging, resolves the config, prints it for `--dry`, and turns a missing build dependency into exit status 1.

Read this together with [`scripts/README.md`](../README.md) for package ownership and [`scripts/maintenance.md`](../maintenance.md) for source, generated-file, CJK and release procedures.

## One class per output type

An output type is a subclass of `Output` ([`output.py`](output.py)). It says where it lives, what it is made from, which files it owns, what rebuilds it and how to build it, so `main.py` never special-cases a type, apart from the gftools compile step for `compiled` outputs.

| Method                  | Question                                   | Example (`Woff2`)                          |
| ----------------------- | ------------------------------------------ | ------------------------------------------ |
| `name`                  | What is it called?                         | `"woff2"`                                  |
| `dirname()`             | Which directory under `fonts/`?            | `"Woff2"`                                  |
| `deps()`                | What is it made from?                      | `("ttf",)`                                 |
| `files(directory)`      | Which files does it own?                   | `MapleMono-<Style>.woff2` for each style   |
| `key()`, `inputs()`     | What rebuilds it?                          | styles changed / sources or code are newer |
| `postprocess(layout, executor)` | How is it built?                         | convert the TTFs                           |

Outputs of the same `group` are built by one call to `postprocess_all`; only the CJK outputs use it, to share one CJK base per locale.

[`format/`](format/) groups outputs by the inputs and processing they share.

| Output                                   | Class and module                                                       | Made from                                         |
| ---------------------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------- |
| `variable`                               | `Variable` in [`format/variable.py`](format/variable.py)               | committed sources                                 |
| `ttf`                                    | `Ttf` in [`format/ttf.py`](format/ttf.py)                              | committed sources                                 |
| `otf`                                    | `Otf` in [`format/otf.py`](format/otf.py)                              | committed sources                                 |
| `ttf-autohint`                           | `TtfAutohint` in [`format/ttf_autohint.py`](format/ttf_autohint.py)    | `ttf`                                             |
| `woff2`                                  | `Woff2` in [`format/woff2.py`](format/woff2.py)                        | `ttf`                                             |
| `nf`                                     | `NerdFont` in [`format/nerd_font/static.py`](format/nerd_font/static.py) | `ttf-autohint` or `ttf` (hinting on or off)      |
| `nf-variable`                            | `NerdFontVariable` in [`format/nerd_font/variable.py`](format/nerd_font/variable.py) | `variable` (and the static base with FontPatcher) |
| `<locale>-static`, `nf-<locale>-static`  | `CJKStatic` in [`format/cjk/static.py`](format/cjk/static.py)          | the Nerd Font or plain static Maple, plus a CJK base |
| `<locale>-variable`, `nf-<locale>-variable` | `CJKVariable` in [`format/cjk/variable.py`](format/cjk/variable.py) | variable Maple (plain or Nerd Font), plus a CJK base |

## Build stages

- [`command.py`](command.py) handles the CLI and reports build settings and results. [`main.py`](main.py) owns the build sequence and temporary directories.
- [`compiler/`](compiler/__init__.py) restores cached formats/styles, prepares the two Designspaces in [`compiler/sources.py`](compiler/sources.py), and uses [`compiler/gftools.py`](compiler/gftools.py) to stage them, run gftools and collect the raw files. Formats with the same required style set can share a gftools run; a partial TTF style update compiles only its missing styles. gftools owns compiler parallelism; Maple's worker pool only controls its own tasks. It preserves the builder's named instances and adjusts `fvar` weights only when they differ from Designspace user coordinates.
- `task.py designspace` sets style links, italic angles and caret slopes in the sources. [`format/compiled_base.py`](format/compiled_base.py) with [`format/variable.py`](format/variable.py), [`format/ttf.py`](format/ttf.py) and [`format/otf.py`](format/otf.py) applies the configured family and instance names, weight classes, version, language metadata and CFF fixes. `--googlefonts` uses the committed gftools recipe and sources unchanged, then adds only fixed language metadata. It ignores both the build cache and compiler cache. [`format/ttf_autohint.py`](format/ttf_autohint.py) and [`format/woff2.py`](format/woff2.py) consume unhinted TTFs.
- [`finish.py`](finish.py) runs optional archiving and Fontspector checks.
- [`format/nerd_font/source.py`](format/nerd_font/source.py) gets the Nerd Font glyphs from a prebuilt base or FontPatcher.
- `main.py` warms up the optional `maple_font_native` PyO3 wheel via [`utils/native.py`](../utils/native.py) lazily right before the first postprocess group that uses it (CJK, variable Nerd Font, or prebuilt-base static Nerd Font). Config resolution, `--dry`, plain Latin builds, compilation, and FontPatcher-only static Nerd Font builds never download `manifest.json` or wheels; offline environments, unsupported platforms, or `MAPLE_NO_NATIVE=1` fall back to pure Python.
- `CJKStatic` and `CJKVariable` are `CJKOutput`s ([`format/cjk/output.py`](format/cjk/output.py)). `CJKOutput.postprocess_all` merges the outputs of one locale together so they share one CJK base. [`format/cjk/base.py`](format/cjk/base.py) resolves local or published CJK bases and tracks local content identity in `fonts/build-cache.json`; [`format/cjk/postprocess.py`](format/cjk/postprocess.py) and [`cjk/feature_filter.py`](../cjk/feature_filter.py) support the merge.
- [`selection.py`](selection.py) (`OutputPlanner`) holds one object per output type, answers `wanted()`, `stale()` and `layout()`, and computes keys.

## Up to date

[`cache.py`](cache.py) works like `make`. An output is up to date when its resolved configuration key matches and its files are fresh against the inputs and code. For ordinary outputs, that check is grouped by output; TTF uses one record per style:

1. Each required file has a matching key recorded in `fonts/build-cache.json`. TTF keys combine the resolved base-font configuration with one style; changing the requested style set does not invalidate shared styles.
2. Every required file exists and has content.
3. Every file is newer than its inputs: `inputs()`, the outputs it is made from that already exist in `fonts/`, and the code under `scripts/`.

Only modification times are compared; file contents are never hashed. This assumes one person rebuilding on one machine. After copying fonts in from elsewhere with different timestamps, use `--no-cache`.

- Outputs that nobody asked for but others need (for example `ttf` under `--format woff2`) are built under `fonts/.cache/temp/internal/` and deleted afterwards, unless a valid copy already sits in `fonts/`.
- `CompileCache` keeps raw gftools output in `fonts/.cache/gftools/<key>/`, so changing only post-processing configuration/code does not recompile. TTF raw keys are per style; other formats keep their existing grouped keys. `_COMPILE_CODE` in `cache.py` tracks the compile-time modules, including `compiler/`. Ordinary builds apply the family name and line height after compilation, so changing them reuses raw fonts while regenerating the affected final outputs. The Google Fonts delivery still uses its fixed recipe.
- `--no-cache` deletes `fonts/` first and disables reuse of both finished outputs and raw compiler products.

## Layout of one run

`layout` maps each output name to the directory it uses in this run: `fonts/<Dir>` for requested or reusable outputs, `fonts/.cache/temp/internal/<Dir>` for private ones. Builders read their inputs from `layout[dep]` and write to `layout[self.name]`, so they never need to know which case applies.

## Failure behavior

`fonts/.cache/temp/` is removed in a `finally` block. Cache records for files about to be overwritten are invalidated before building; a failed build therefore preserves unaffected per-style records and retries missing or overwritten styles on the next run.
