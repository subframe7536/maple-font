# Rust Crates (`fontoxide`)

This workspace implements the architecture tracked in issue #906 and addresses
CFF/CFF2 feature freezing from issue #896 using
[`MuTsunTsai/fontoxide`](https://github.com/MuTsunTsai/fontoxide).

## Layout

- `maple-font-core`: Pure Rust library with no Python or JS glue. Exposes
  `inspect_font` and `patch_font` for already-compiled TTF/OTF/VF binaries:
  - Feature freezing (`calt` disable, `moving_rules` migration, `LookupType 1`
    and `LookupType 7` extension single substitutions, private copies of `glyf`
    components to preserve unselected composites and prevent cycles, synchronized `gvar` deltas and
    `HVAR`/`VVAR` index maps, and `CFF`/`CFF2`
    charstring + `PrivateRef`/`TopDict.fd_select`/`CharStrings.fd_select`
    copying for CID-keyed fonts). Baked single-substitution lookups are detached
    from the frozen feature. Reapplying a frozen feature does not grow the glyph set.
    Rust and Python preserve the entire feature and warn if it mixes contextual
    and single substitutions, shares a lookup that could chain substitutions,
    depends on glyph IDs distinguished by a later live default-active GSUB lookup
    (`calt`, `ccmp`, `clig`, `liga`, `locl`, `rclt`, `rlig`), or depends on glyph
    IDs used for positioning. Maple Mono is monospace and does not perform GPOS
    spacing adjustments, so GPOS is not rewritten; only explicit `PairPos` format 1
    is checked for disjoint glyphs and other GPOS formats conservatively prevent baking.
  - `standard_zero` (`zero` ↔ `zero.zero` swap).
  - Line height metrics (`hhea` + `OS/2`).
  - Font renaming (`name` table, RIBBI, `fvar` instance PostScript prefixes,
    `CFF` `TopDict`, `head.fontRevision`, >31-char warnings).
  - `codepoint_alias` (with automatic format 12 cmap fallback above `U+FFFF`).
  - `weight_mapping` (`OS/2.usWeightClass` on static fonts; `OS/2`, `fvar`,
    `avar`, and `STAT` on Maple variable fonts with `wght` endpoints 100 and 800).
    Changing an intermediate weight other than Regular requires its source
    coordinate in a named `fvar` instance or a labeled `STAT` axis value.
  - `legacy_thin_weight_class` (static Thin and ExtraLight faces only).
  - Feature `cjk` (enabled only in `maple-font-py`, excluded from WASM):
    - `merge_ttfonts` (with optional `remove_extra_overlaps` via pure-Rust
      `linesweeper` and composite GID remapping). Both inputs must be static.
      A format 0 cmap needs a format 12 fallback when either the new codepoint
      or the assigned glyph ID exceeds 255.
      Adding glyphs to a base with vertical metrics (`vmtx`) is unsupported.
    - `merge_vf` and `merge_masters_into_vf` (variable-font merging with
      private composite cloning and `gvar` weight deltas). Adding glyphs via
      `merge_masters_into_vf` requires static masters. Merges that add no
      glyphs preserve the original metric-variation tables. New glyphs cannot
      be merged if doing so would lose metric variations or if the base has
      vertical metrics (`vmtx`), which these APIs do not extend.
    - `convert_cff_fonts_to_glyf` (parallel `Cu2QuMultiPen` conversion via
      `fontoxide-cu2qu` and `rayon`).
    - `change_glyph_width_or_scale` (CJK width/scale transform with separate
      fullwidth punctuation scaling, composite decomposition, and special glyph
      width/offset adjustment). Instantiate fonts with `gvar` before applying
      this static transform.
    - `remove_overlaps_font` (`fontoxide-ttlib/pathops`; instantiate variable
      fonts first). Explicit overlap removal also processes unflagged contours.
    - `instantiate_variable_font` (with optional fused `SourceMasterTransform`
      covering outline transform, width normalization, CFF-to-`glyf` `cu2qu`,
      and metric recalculation) and parallel `instantiate_variable_font_batch`
      (`fontoxide-varlib::instancer`, `scale_upem`, `rayon`). Source master
      transforms require a fully instantiated font.
- `maple-font-wasm`: Thin raw C ABI wrapper (no `wasm-bindgen`) targeting
  `wasm32-unknown-unknown` (no `cjk` bloat). Built by
  `website/scripts/build-wasm.ts` using `--profile wasm-release` (`opt-level = "z"`,
  `strip = true`, `panic = "abort"`) into two lazy-loaded Vite `?init` bundles:
  - `maple_font_wasm.wasm`: core TTF/OTF/VF build (`--no-default-features`).
  - `maple_font_wasm_woff2.wasm`: superset build with `woff` (`brotli` +
    `zopfli`), loaded only when patching `.woff2` inputs.
- `maple-font-py`: Thin PyO3 (`abi3-py313`) extension built via `maturin` as
  `maple_font_native` (with `cjk` feature enabled). Published by
  `.github/workflows/native-wheels.yml` as rolling precompiled wheels plus
  `manifest.json` in the fixed `build-font-wheel` GitHub release tag (assets
  are replaced in place rather than creating new tags), and downloaded on demand
  only for NF/CJK builds via `scripts/utils/native.py` (no Rust required for
  end users).

## Local checks

```sh
cargo fmt --check -p maple-font-core
cargo check --workspace
cargo test -p maple-font-core --features woff,cjk
cargo check -p maple-font-wasm --target wasm32-unknown-unknown
```

Minimal CFF, CFF2, and CID-keyed CFF regression fixtures for #896 live under
`crates/maple-font-core/tests/fixtures/`.

The default suite builds a small CFF2 test font in memory. To also test the
external Japanese variable font, place `ResourceHanRoundedJP-VF.otf` under
`sources/cjk/variable-source/` and run the following command.

```sh
cargo test -p maple-font-core --features cjk --test cjk_tests instantiate_cff2_masters_to_glyf_preserves_multi_master_topology -- --ignored
```

To benchmark a real CJK master set (file I/O excluded from the printed time):

```sh
cargo build --locked --release -p maple-font-core --features cjk --example bench_master_merge
/usr/bin/time -v target/release/examples/bench_master_merge base-vf.ttf min.ttf regular.ttf max.ttf
```

Run both revisions on the same files. Use distinct master files to exercise the
endpoint path; passing the same master three times benchmarks the reuse fast path.

## Shared feature metadata

`sources/features/metadata.json` is generated by `uv run task.py fea` and keeps
`moving_rules`, `normal_enabled`, and feature descriptions synchronized across
Python, Rust, and the browser UI.
