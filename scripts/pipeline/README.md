# Maple Build Pipeline

[`main.py`](main.py) `main()` is the whole build, written as the steps a person would list:

```python
def run_build(cfg):
    started = announce_build(cfg)
    if not cfg.cache:
        clear_build_outputs()

    cache = Cache(cfg)
    outputs = Outputs(cfg, cache)
    wanted = outputs.wanted()             # what the config asks for
    stale = outputs.stale()               # what is missing or out of date, plus what it needs
    layout = outputs.layout(stale)        # where each of them lives in this run

    try:
        build_outputs(cfg, stale, layout)
    finally:
        clear_temporary_build_files()
    if cfg.cleanup:
        clear_compile_cache()

    prune_unowned_output_files(wanted, layout)
    write_build_record(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)
```

`main()` calls `run_command(run_build, ...)` from [`command.py`](command.py): it parses arguments, applies `--debug` to logging, resolves the config, prints it for `--dry`, and turns a missing build dependency into exit status 1.

Read this together with [`scripts/README.md`](../README.md) for package ownership and [`scripts/maintenance.md`](../maintenance.md) for source, generated-file, CJK and release procedures.

## One class per output type

An output type is a subclass of `Output` ([`outputs.py`](outputs.py)). It says where it lives, what it is made from, which files it owns, what rebuilds it and how to build it, so `main.py` never special-cases a type, apart from the gftools compile step for `compiled` outputs.

| Method                  | Question                                   | Example (`Woff2`)                          |
| ----------------------- | ------------------------------------------ | ------------------------------------------ |
| `name`                  | What is it called?                         | `"woff2"`                                  |
| `dirname()`             | Which directory under `fonts/`?            | `"Woff2"`                                  |
| `deps()`                | What is it made from?                      | `("ttf",)`                                 |
| `files(directory)`      | Which files does it own?                   | `MapleMono-<Style>.woff2` for each style   |
| `key()`, `inputs()`     | What rebuilds it?                          | styles changed / sources or code are newer |
| `build(layout, executor)` | How is it built?                         | convert the TTFs                           |

Outputs of the same `group` are built by one call to `build_all`; only the CJK outputs use it, to share one CJK base per locale.

All output types live in [`format/`](format/), one module each.

| Output                                   | Class and module                                                       | Made from                                         |
| ---------------------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------- |
| `variable`                               | `Variable` in [`format/variable.py`](format/variable.py)               | committed sources                                 |
| `ttf`                                    | `Ttf` in [`format/ttf.py`](format/ttf.py)                              | committed sources                                 |
| `otf`                                    | `Otf` in [`format/otf.py`](format/otf.py)                              | committed sources                                 |
| `ttf-autohint`                           | `TtfAutohint` in [`format/ttf_autohint.py`](format/ttf_autohint.py)    | `ttf`                                             |
| `woff2`                                  | `Woff2` in [`format/woff2.py`](format/woff2.py)                        | `ttf`                                             |
| `nf`                                     | `NerdFont` in [`format/nerd_font/static.py`](format/nerd_font/static.py) | `ttf-autohint` or `ttf` (hinting on or off)      |
| `nf-variable`                            | `NerdFontVariable` in [`format/nerd_font/variable.py`](format/nerd_font/variable.py) | `variable` (and the static base with FontPatcher) |
| `<locale>-static`, `nf-<locale>-static`  | `CJKStatic` in [`format/cjk_static.py`](format/cjk_static.py)          | the Nerd Font or plain static Maple, plus a CJK base |
| `<locale>-variable`, `nf-<locale>-variable` | `CJKVariable` in [`format/cjk_variable.py`](format/cjk_variable.py) | variable Maple (plain or Nerd Font), plus a CJK base |

Code that is not an output stays outside `format/`:

- Variable, TTF and OTF are compiled by one gftools run before any output is built. `compile_fonts` ([`compile.py`](compile.py)) does it for every stale output with `compiled = True`; each of those outputs then names and tidies its own raw fonts with the helpers in [`postprocess.py`](postprocess.py).
- [`format/nerd_font/source.py`](format/nerd_font/source.py) gets the Nerd Font glyphs from a prebuilt base or FontPatcher.
- `CJKStatic` and `CJKVariable` are `CJKOutput`s ([`format/cjk/output.py`](format/cjk/output.py)). `CJKOutput.build_all` merges the outputs of one locale together so they share one CJK base. [`format/cjk/postprocess.py`](format/cjk/postprocess.py) and [`format/cjk/feature_filter.py`](format/cjk/feature_filter.py) support the merge.
- [`selection.py`](selection.py) (`Outputs`) holds one object per output type, answers `wanted()`, `stale()` and `layout()`, and computes keys.

## Up to date

[`cache.py`](cache.py) works like `make`. An output is up to date when all of this holds:

1. Its key matches the one recorded in `fonts/build-cache.json`. The key hashes the output's own config (`key()`) and the keys of everything it is made from.
2. Every file it owns exists and has content.
3. Every file is newer than its inputs: `inputs()`, the outputs it is made from that already exist in `fonts/`, and the code under `scripts/`.

Only modification times are compared; file contents are never hashed. This assumes one person rebuilding on one machine. After copying fonts in from elsewhere with different timestamps, use `--no-cache`.

- Outputs that nobody asked for but others need (for example `ttf` under `--format woff2`) are built under `fonts/temp/internal/` and deleted afterwards, unless a valid copy already sits in `fonts/`.
- `CompileCache` keeps raw gftools output in `fonts/.cache/gftools/<key>/`, so changing only post-processing code does not recompile. Only changes to compile-time code (`feature/`, `font_ops/designspace.py`, `font_ops/transform/`, `pipeline/compile.py`) or the sources do.
- `--no-cache` deletes `fonts/` first. `--cleanup` removes `fonts/.cache` after the build.

## Layout of one run

`layout` maps each output name to the directory it uses in this run: `fonts/<Dir>` for requested or reusable outputs, `fonts/temp/internal/<Dir>` for private ones. Builders read their inputs from `layout[dep]` and write to `layout[self.name]`, so they never need to know which case applies.

## Failure behavior

`fonts/temp/` is removed in a `finally` block. The cache record is written only after every output was built, so a failed build leaves no record and the next run rebuilds what is missing.
