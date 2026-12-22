# Maple Build Pipeline

[`build.py`](build.py) `main()` is the whole build, written as the steps a person would list:

```python
@Command
def main(cfg):
    started = announce_build(cfg)
    if not cfg.cache:
        delete_previous_outputs()

    cache = Cache(cfg)
    outputs = Outputs(cfg, cache)
    wanted = outputs.wanted()             # what the config asks for
    stale = outputs.stale()               # what is missing or out of date, plus what it needs
    layout = outputs.layout(stale)        # where each of them lives in this run

    try:
        build_stale_outputs(cfg, stale, layout)
    finally:
        delete_temporary_files()
    if cfg.cleanup:
        delete_compile_cache()

    remove_outdated_files(wanted, layout)
    remember_build(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)
```

`@Command` ([`command.py`](command.py)) turns this into the command line: it parses arguments, applies `--debug` to logging, resolves the config, prints it for `--dry`, and turns a missing build dependency into exit status 1.

Read this together with [`scripts/README.md`](../README.md) for package ownership and [`scripts/maintenance.md`](../maintenance.md) for source, generated-file, CJK and release procedures.

## One class per output type

An output type is a subclass of `Output` ([`outputs.py`](outputs.py)). It says where it lives, what it is made from, which files it owns, what rebuilds it and how to build it, so `build.py` never special-cases a type.

| Method                  | Question                                   | Example (`Woff2`)                          |
| ----------------------- | ------------------------------------------ | ------------------------------------------ |
| `name`                  | What is it called?                         | `"woff2"`                                  |
| `dirname()`             | Which directory under `fonts/`?            | `"Woff2"`                                  |
| `deps()`                | What is it made from?                      | `("ttf",)`                                 |
| `files(directory)`      | Which files does it own?                   | `MapleMono-<Style>.woff2` for each style   |
| `key()`, `inputs()`     | What rebuilds it?                          | styles changed / sources or code are newer |
| `build(layout, executor)` | How is it built?                         | convert the TTFs                           |

Outputs of the same `group` are built by one call to `build_all`, for outputs that share work.

| Output                                   | Class                                                         | Made from                                         |
| ---------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------- |
| `variable`                               | `Variable` in [`format/variable.py`](format/variable.py)                    | committed sources                                 |
| `ttf`, `otf`                             | `Ttf`, `Otf` in [`format/ttf.py`](format/ttf.py), [`format/otf.py`](format/otf.py)        | committed sources                                 |
| `ttf-autohint`                           | `TtfAutohint` in [`format/ttf_autohint.py`](format/ttf_autohint.py)         | `ttf`                                             |
| `woff2`                                  | `Woff2` in [`format/woff2.py`](format/woff2.py)                             | `ttf`                                             |
| `nf`                                     | `NerdFont` in [`nerd_font/static.py`](nerd_font/static.py)    | `ttf-autohint` or `ttf` (hinting on or off)       |
| `nf-variable`                            | `NerdFontVariable` in [`nerd_font/variable.py`](nerd_font/variable.py) | `variable` (and the static base with FontPatcher) |
| `<locale>-<mode>`, `nf-<locale>-<mode>`  | `CJKStatic`, `CJKVariable` in [`cjk/`](cjk/)                  | the Nerd Font or plain Maple output, plus a CJK base |

- `Variable`, `Ttf` and `Otf` are `BaseFormat`s (the `format/` package holds every Variable, TTF, OTF, AutoHint and WOFF2 output) ([`format/base_format.py`](format/base_format.py)). `BaseFormat.build_all` runs one gftools run ([`compile.py`](compile.py)) for all of them and then names and tidies each font.
- `CJKStatic` and `CJKVariable` are `CJKOutput`s ([`cjk/output.py`](cjk/output.py)). `CJKOutput.build_all` merges the outputs of one locale together so they share one CJK base.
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
