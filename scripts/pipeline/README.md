# Maple Build Pipeline

[`build.py`](build.py) is the whole build. It decides which outputs the config asks for, skips the ones that are up to date, and builds the rest in dependency order.

```python
want = wanted_outputs(cfg)                 # what the config asks for
todo = []                                  # want, minus what is up to date, plus what those still need
for name in want:
    need(name)                             # up to date? else need(each dep), then todo.append(name)

with executor:
    build_base(...)                        # variable / ttf / otf: one gftools run, then post-process
    ttf_autohint.build, woff2.build, nf.build, nf_variable.build   # in todo order
    cjk.build(...)                         # per locale

prune(...); cache.record(...); write build-config.json; archive; qa
```

Read this together with [`scripts/README.md`](../README.md) for package ownership and [`scripts/maintenance.md`](../maintenance.md) for source, generated-file, CJK and release procedures.

## One output type, one module

An output type is a module (or package) here. It names itself and answers five questions, so `build.py` never special-cases a type:

| Question          | Function                      | Example (`woff2`)                          |
| ----------------- | ----------------------------- | ------------------------------------------ |
| Name              | `name`                        | `"woff2"`                                  |
| Directory         | `dirname(cfg)`                | `"Woff2"`                                  |
| Made from         | `deps(cfg)`                   | `("ttf",)`                                 |
| Files it owns     | `files(cfg, directory)`       | `MapleMono-<Style>.woff2` for each style   |
| Rebuilt when      | `key(cfg)`, `inputs(cfg)`     | styles changed / sources or code are newer |

The contract is `Output` in [`outputs.py`](outputs.py).

| Output           | Module                                                                | Made from                                         |
| ---------------- | --------------------------------------------------------------------- | ------------------------------------------------- |
| `variable`       | [`variable.py`](variable.py)                                          | committed sources                                 |
| `ttf`, `otf`     | [`ttf.py`](ttf.py), [`otf.py`](otf.py)                                | committed sources                                 |
| `ttf-autohint`   | [`ttf_autohint.py`](ttf_autohint.py)                                  | `ttf`                                             |
| `woff2`          | [`woff2.py`](woff2.py)                                                | `ttf`                                             |
| `nf`             | [`nerd_font/static.py`](nerd_font/static.py)                          | `ttf-autohint` or `ttf` (hinting on or off)       |
| `nf-variable`    | [`nerd_font/variable.py`](nerd_font/variable.py)                      | `variable` (and the static base with FontPatcher) |
| `<locale>-<mode>`, `nf-<locale>-<mode>` | [`cjk/`](cjk/)                         | the Nerd Font or plain Maple output, plus a CJK base |

`variable`, `ttf` and `otf` share one gftools run ([`compile.py`](compile.py)); their modules only name and tidy the compiled fonts.

## Up to date

[`cache.py`](cache.py) works like `make`. An output is up to date when all of this holds:

1. Its key matches the one recorded in `fonts/build-cache.json`. The key is a hash of the output's own config (`key(cfg)`) and the keys of everything it is made from.
2. Every file it owns exists and has content.
3. Every file is newer than its inputs: `inputs(cfg)`, the outputs it is made from that already exist in `fonts/`, and the code under `scripts/`.

Only modification times are compared; file contents are never hashed. This assumes one person rebuilding on one machine. After copying fonts in from elsewhere with different timestamps, use `--no-cache`.

- Outputs that nobody asked for but others need (for example `ttf` under `--format woff2`) are built under `fonts/temp/internal/` and deleted afterwards, unless a valid copy already sits in `fonts/`.
- Raw gftools output is kept in `fonts/.cache/gftools/<key>/`, so changing only post-processing code does not recompile. Only changes to compile-time code (`feature/`, `font_ops/designspace.py`, `font_ops/transform/`, `pipeline/compile.py`) or the sources do.
- `--no-cache` deletes `fonts/` first. `--cleanup` removes `fonts/.cache` after the build.

## Layout of one run

`layout` maps each output name to the directory it uses in this run: `fonts/<Dir>` for requested or reusable outputs, `fonts/temp/internal/<Dir>` for private ones. Builders read their inputs from `layout[dep]` and write to `layout[name]`, so they never need to know which case applies.

## Failure behavior

`fonts/temp/` is removed in a `finally` block. The cache record is written only after every output was built, so a failed build leaves no record and the next run rebuilds what is missing. Only `BuildDependencyError` is turned into a logged exit status by the CLI.
