# Audit: `build.py` options and OpenType features

Scope: review every `build.py` option, enumerate every OpenType feature in the built fonts, check shaping with HarfBuzz, and check feature-switch combinations.

## Method and limits

- Environment: Python 3.13 venv with fontTools 4.69, gftools 0.10.11, uharfbuzz 0.57 (HarfBuzz) and `hb-shape` 7.0.0. No network restrictions on PyPI.
- Fonts under test were built from the repository sources with `build.py --format ttf --debug --no-cache` (Regular and Italic static TTF). 40 build variants were produced (see "Variants built").
- Shaping corpus: about 1000 strings per style. It contains every ligature listed in `documentation/opentype-features.md` in 5 contexts (bare, padded, between letters, between digits, in parentheses), all ASCII/Cyrillic single characters, the `ss08` to `ss11` operators, tag spellings, and word lists.
- Oracle used instead of a visual guess:
  1. Name-level: an enabled feature must change glyph names to the `.<tag>` variant it documents.
  2. Structure-level: after stripping `.cvNN/.ssNN/.locl*` suffixes, a `cv*` or `zero` feature must not change which ligature glyphs form.
  3. Frozen vs runtime: a font built with `--feat X` must look the same (rasterised) as the default font shaped with `X` switched on at runtime.
  4. Pairwise: all 1378 feature pairs per style are classified per glyph position (independent, A wins, B wins, composed, suppressed, emergent).
  5. Higher order: 3000 random subsets per style (sizes 3 to 53) plus exhaustive 2^10 subsets of the Italic letter/stroke group, checking that any feature whose effect disappears is explained by a pairwise conflict.
- Not verified: CJK builds (`--cjk`, `cv95` to `cv99`, `--cjk-variable`, `--cjk-narrow`), Nerd Font builds (need FontPatcher or native wheel downloads), `ttf-autohint`, `otf`, `woff2`, variable fonts, `--legacy-thin-weight-class` output (only Thin and ExtraLight are affected, and `--debug` builds only Regular/Italic). These were reviewed statically only. `fontspector` QA (`--qa`) was not run.
- Visual checks were rasterised with a small Pillow renderer. They show shape differences, not design quality.

## Feature inventory (53 user-facing GSUB features per style)

| Group | Tags | Regular | Italic |
| --- | --- | --- | --- |
| Character variants | cv01 to cv13 | active | cv01 active, cv02 to cv13 present but empty |
| Italic variants | cv31 to cv47 | present but empty | active |
| Symbol variants | cv61 to cv69 | active | active |
| Stylistic sets | ss01 to ss05, ss07 to ss13 | active | active |
| Italic stroke set | ss06 | present but empty | active |
| Zero | zero | active | active |
| Layout | calt, ccmp, locl (11 language records), case, aalt, frac, numr, dnom, sups, subs, sinf, ordn | active | active |

There is no GPOS table (monospace).

Per-feature isolation results (each feature alone vs baseline, both styles) agree with `documentation/opentype-features.md` for all features:

- Glyph variants are named `<glyph>.<tag>` (for example `a.cv02`, `equal_equal.liga.ss01`). `cv69` reuses `.cv01` glyphs by design. `ss12`/`ss13` use `.loclBGR`/`.loclSRB`.
- Single-feature runs never change ligature structure for any `cv*`/`zero` feature (check 2 above). Only `ss03`, `ss05`, `ss07` to `ss11` change structure, as documented.
- `>>` and `>>>` form no ligature by default and need a following context or `ss07`. This matches the "Notice" in the docs.
- `ccmp`, `locl` (Turkic dotted i, Catalan `l·l`, Romanian comma-below, Bulgarian and Serbian Cyrillic), `frac/numr/dnom`, `sups/subs/sinf`, `ordn` and `zero` on super/subscript digits behave as expected.

## Findings: `build.py` options

Severity: M = affects produced fonts, L = misleading behaviour or UX, I = informational.

### B1 (M, Fixed) Frozen contextual rules run before the ligatures they depend on

**Fixed** in commit db05fe89 (`scripts/feature/apply/source.py`): moved calt rules now run as uniquely named copies inside calt after the existing calt lookups. The text below describes the behaviour before the fix.

`--feat ss11` (and `ss11` frozen through `config.json`, or `--feat` lists that include it) produces wrong glyphs. Frozen outcome compared with enabling `ss11` at runtime:

- `|=`: runtime gives `bar_equal.liga.ss11`, frozen gives plain `bar_equal.liga`. The ss11 form is lost.
- `=/=`: runtime keeps `equal_slash_equal.liga`, frozen gives `equal SPC slash_equal.liga.ss11`. The not-equal ligature is broken and a `/=` ligature is drawn over its tail.

Cause: `scripts/feature/apply/source.py`, `_rewrite_frozen_feature` moves the rules of a "moving" feature into `calt` and `_insert_definitions_before_features` hoists the lookup definitions before the first feature block. Hoisted lookups get lower lookup indices than the lookups nested inside `calt`, so they run before the ligature glyphs (`bar_equal.liga`, `equal_slash_equal.liga`) exist. At runtime the same lookups sit after `calt`, so the order is different.

`ss03`, `ss07`, `ss08`, `ss09`, `ss10` frozen alone match runtime. `--normal` (which freezes `ss07` and `ss08`) matches runtime.

### B2 (M, Fixed) Frozen single substitutions use the opposite precedence to runtime

**Fixed** in commit db05fe89 (`scripts/feature/apply/source.py` and `fonts.py`): frozen single substitutions are resolved in GSUB lookup order, so the earliest lookup wins. The text below describes the behaviour before the fix.

When two enabled features rewrite the same glyph, runtime lookup order lets the earlier lookup win (the later lookup no longer matches the already-substituted glyph). Frozen builds copy outlines in `freeze_config` order, so the later one overwrites. Examples (frozen font vs same features at runtime):

- `--feat cv63,cv64`: `<=` is `cv64` frozen, `cv63` at runtime.
- `--feat ss02,cv64`: `<=` and `>=` are `ss02` frozen, `cv64` at runtime.
- `--feat ss01,cv68`: `===` is `ss01` frozen, `cv68` at runtime.

Other overlapping pairs (`cv01`/`cv65`, `cv03`/`cv06`, `cv33`/`cv39`) matched. Code: `scripts/feature/apply/source.py::_single_substitutions`, `scripts/feature/apply/fonts.py::apply_ufo_substitutions` and `apply_ttfont_substitutions`.

### B3 (L, Fixed) `--debug` does not skip Nerd Font when NF is requested explicitly


**Fixed** in `scripts/config/cli/overrides.py` (`apply_nerd_font_cli`). **Decision**: follow `--help`. NF options are applied first and `--debug` disables Nerd Font afterwards, with a warning when `--nf`, `--nf-mono`, `--nf-propo`, `--nf-variable` or `--font-patcher` was given. The text below describes the behaviour before the fix.
`--help` says `--debug` skips OTF/WOFF2/Nerd Font outputs. `apply_nerd_font_cli` in `scripts/config/cli/overrides.py` first forces `nerd_font.enable = False` when debug is set, then `--nf`, `--nf-mono`, `--nf-propo`, `--nf-variable` or `--font-patcher` turn it on again. `OutputPlanner.wanted()` in `scripts/pipeline/selection.py` has no debug check for NF. Result: `--debug --nf` plans `['variable','ttf','nf']`.

### B4 (L, Fixed) `--debug --format woff2` (or `otf`) builds nothing and reports success


**Fixed** in `apply_cli_overrides`. **Decision**: an error, because nothing could be built. `--debug` with only `otf` and/or `woff2` and no CJK selection stops with a message that names the skipped formats. Mixed lists such as `--format otf,ttf` still build `ttf` without a message. The text below describes the behaviour before the fix.
`wanted()` drops `otf` and `woff2` in debug mode. With only those formats requested, the planned output list is empty and the command finishes without an error or warning.

### B5 (L, Documented) `--apply-fea-file` silently ignores generator options


**Decision**: no behaviour change. `documentation/cli.md` and `--help` now say that the checked-in files are used as they are, and `warn_ignored_generator_options` logs a warning when `--remove-tag-liga`, `--no-infinite-arrow` or `--normal` is combined with `--apply-fea-file`. The text below describes the behaviour.
The checked-in `.fea` file replaces the generated source, so `--remove-tag-liga`, `--no-infinite-arrow` and the italic-calt removal of `--normal` have no effect. Measured: `--apply-fea-file --remove-tag-liga --no-infinite-arrow --normal` shaped identically to the default build for `[TODO]`, `-------`, `x<=<y` and Italic `al`. Freeze rules (`--feat`, `--normal` feature list, `--no-liga`) still apply. The help text does not mention this. With default options the file path and the generator path produce identical shaping for all 53 features in both styles (0 differences).

### B6 (L, Fixed) `--feat` and `config.json` accept unknown or wrongly cased names


**Fixed** with `validate_feature_names` in `scripts/config/normalize.py`, used for `--feat` and `config.json` `feature_freeze`. **Decision**: an error for any name that is not a known feature tag; a wrongly cased name gets a `did you mean 'zero'?` hint, and `calt` points to `--liga` / `--no-liga`. `cv95` to `cv99` remain valid because they are listed freeze features. The text below describes the behaviour before the fix.
`--feat zero,foo` keeps `foo` in `feature.feat` and ignores it. `--feat ZERO`, `--feat Ss01`, `--feat calt` and `--feat cv95` (CN-only tag) are accepted without warning. `config.json` `feature_freeze` accepts unknown keys such as `zzz`, and they are written into the freeze summary (`+calt;+zzz;`). Only the JSON schema in the editor would catch this.

### B7 (L, Fixed) `--no-liga` still ships ligature lookups

**Fixed** in `scripts/feature/apply/source.py`: `--no-liga` (or `"ligature": false`) removes the `ss03`, `ss07` to `ss11` rules and tags unless that feature is frozen on through `--feat` or `feature_freeze`. A frozen set is kept and applied. The text below describes the behaviour before the fix.

`--no-liga` removes `calt` contents, but `ss03`, `ss07`, `ss08`, `ss09`, `ss10` and `ss11` keep their own feature blocks, so enabling them at runtime still creates ligatures in an `NL` font (`[info]`, `>>>`, `a>>=b`, `a~=b`, `a=~b`, `a/=b` verified). `--feat ss07` together with `--no-liga` is accepted and has no frozen effect. Features that depend on calt ligature glyphs (`ss01`, `ss02`, `ss04`, `ss05`, `ss06`, `cv63`, `cv64`, `cv66`, `cv68`) become no-ops, which is expected.

### B8 (L, Fixed) `--remove-tag-liga` does not remove the `ss03` tag ligatures

**Fixed** together with B7: `--remove-tag-liga` removes `ss03` unless it is frozen on. The text below describes the behaviour before the fix.

`ss03` ("any case in tags") still produces `tag_todo.liga` for `[todo]` in a `--remove-tag-liga` font.

### B9 (L, Won't fix) Moving-rule features do not follow `calt` at runtime

**Decision**: kept as is. The sets are separate opt-in features, so a user who turns one on asked for its ligatures. Removing them in the build is covered by B7 and B8. Making them depend on `calt` at runtime would need rule changes in every set and would change the default font. The text below describes the behaviour.

In the default font `ss03`, `ss07` to `ss11` are separate features. An editor that disables ligatures by turning `calt` off still gets these ligatures when the user turns the set on (verified: `[todo]` with `{calt: off, ss03: on}` forms `tag_todo.liga`).

### B10 (L, Fixed) `--feat cv35` removes all Italic `calt`, including `ff`/`tt`

**Fixed** in `scripts/feature/calt/__init__.py` and `italic.py`: `remove_italic_calt` now keeps the `ff` and `tt` rules and drops only the connected `l` ligatures. Frozen `cv35` matches runtime `cv35` over the whole Italic corpus. The text below describes the behaviour before the fix.

`generate_fea_string(remove_italic_calt=...)` is true when `cv35` is enabled and `cv46` is not. That removes the whole Italic `calt` lookup, so frozen `cv35` loses the `ff` and `tt` strokes that a runtime `cv35` keeps (rasterised difference 68 px for `ff`, 24 px for `tt`). The connected `l` ligatures are replaced by plain letters in both cases, so those match. `--normal` removes Italic `calt` on purpose.

### B11 (L, Fixed) One-way flags cannot override `config.json`


**Fixed**: `--no-standard-zero`, `--no-remove-tag-liga`, `--no-legacy-thin-weight-class`, `--no-nf-mono`, `--no-nf-propo`, `--no-nf-variable`, `--no-font-patcher`, `--no-cjk-narrow` and `--no-cjk-variable` exist, in the style of `--liga` / `--no-liga` (mutually exclusive with the positive form, `None` when neither is given). A negative flag never turns Nerd Font on. `--cjk-both` and the other command-line-only flags have no `config.json` key, so they got no negative form. The text below describes the behaviour before the fix.
`--standard-zero`, `--remove-tag-liga`, `--legacy-thin-weight-class`, `--nf-mono`, `--nf-variable`, `--font-patcher`, `--cjk-narrow`, `--cjk-variable` have no negative form, so a `true` in `config.json` cannot be switched off from the command line. `documentation/cli.md` says command-line options take precedence over `config.json`. Verified for `standard_zero` and `remove_tag_liga`.

### B12 (L, Fixed) Validation errors are tracebacks


**Fixed** in `scripts/pipeline/command.py`: `run_command` reports a `ValueError` raised while resolving options or `config.json` as `Invalid configuration: ...` and exits with status 2. Errors raised while building still show their traceback. The `--format` and `--cjk-scale-factor` argparse messages no longer name helper functions. The text below describes the behaviour before the fix.
`--line-height 0|-1|nan|inf`, `--cjk xx`, `--nf-variable --cjk cn`, `--cjk-variable --cjk-narrow`, `--qa --format ttf` raise `ValueError` from `apply_cli_overrides` / `parse_line_height` and `run_command` only catches `BuildDependencyError`, so users see a Python traceback. `--format foo` and `--cjk-scale-factor abc` produce argparse errors but name the helper function (`invalid normalize_build_formats value`).

### B13 (I, Fixed) Deprecated aliases


**Decision**: conflicts are errors. `--ttf-only` with a `--format` other than `ttf`, `--cn-scale-factor` with a different `--cjk-scale-factor`, and `--cn-narrow` with `--no-cjk-narrow` stop with a message that tells the user to use the modern option. Without a conflict the aliases behave as before (`--ttf-only` still overrides `config.json` `formats`). The text below describes the behaviour before the fix.
`--ttf-only --format otf` yields `['ttf']` (the deprecated flag overrides an explicit `--format`). `--cn --cn-scale-factor 1.1 --cjk-scale-factor 1.2` yields `(1.1, 1.1)` (alias applied last, as documented in code).

### B14 (M, Fixed) Frozen `--feat ss01,ss09` changes the shape of `~=`

**Fixed** in `scripts/feature/apply/fonts.py`: before baking, unencoded `.liga` composites that use a baked source glyph as a component have those components decomposed, so they keep the unbaked outline. The text below describes the behaviour before the fix.

With `--feat ss01,ss09` frozen, `~=` picks up the ss01 shape, while the same features at runtime keep the plain one. `asciitilde_equal.liga.ss09` is a composite of `equal_equal.liga`, and baking the ss01 outline into `equal_equal.liga` also changes every composite that uses it as a component. This also happens on the code before the B1/B2 fix. A fix would decompose such composites before baking.

### B15 (L, Open) Frozen `ss12`/`ss13` Cyrillic `г`, `д`, `п` differ from runtime

When `ss12`/`ss13` are frozen together with all other `ss*`, `cv*` and `zero` features, the Cyrillic `г`, `д` and `п` do not match the same features switched on at runtime. The mismatch exists on the base commit, before the fixes above. Not investigated further and not fixed. Severity is low because it needs every feature frozen at once.

### Verified as correct

- Name suffixes: `--normal` gives `Normal`, `--no-liga` gives `NL`, `--width narrow|slim` gives `NR|SL`, `--debug` gives `Debug`. Combined names are ordered Normal, NL, width, Debug.
- `--width narrow` and `--width slim`: all advances are 550 and 500, `xAvgCharWidth` follows, `isFixedPitch=1`, and every `.liga` glyph keeps its outline width ratio within 8% of the width ratio.
- `--line-height 1.2`: hhea, OS/2 typo and win metrics become 1224/-360 (original 1020/-300 times 1.2).
- `--standard-zero`: default zero is dotted and `zero` gives slashed. `--standard-zero --feat zero` freezes slashed. `--feat zero` freezes dotted. Default builds are slashed by default and `zero` gives dotted.
- `--normal`: frozen features (`cv01`, `cv02`, `cv33` to `cv36`, `cv61`, `cv62`, `cv69`, `ss05` to `ss08`) match runtime shaping; Italic `calt` removed.
- `--no-infinite-arrow`: only the `*.sta/mid/end.seq` glyphs disappear.
- `--googlefonts` rejects every non-operational option, including `--hinted` and `--cn-rebuild`.
- `--liga/--no-liga`, `--hinted/--no-hinted`, `--nf/--no-nf`, `--cjk-hinted/--no-cjk-hinted` and `--cn/--no-cn` are mutually exclusive in argparse and map to the right config fields. `--nf-mono --nf-propo` resolves to propo. `--nf-mono --no-nf` disables NF.
- `config.json` validation: bad `width`, bad `feature_freeze` values and invalid JSON are rejected.

## Findings: feature combinations

### Pruning

The feature set splits into independent groups. Two features are in the same group when pairwise testing found any position where they interact. Groups (Regular):

1. `cv01`, `cv62`, `cv65`, `cv67`, `ss11`
2. `cv02`, `cv03`, `cv04`, `cv06`, `cv08`, `cv11`, `ss03`
3. `cv63`, `cv64`, `ss02`
4. `cv68`, `ss01`

Italic adds a large letter/stroke group: `cv31` to `cv33`, `cv35`, `cv36`, `cv39`, `cv41`, `cv44` to `cv47`, `ss03`, `ss06`, plus `ss12`/`ss13`. Features outside these groups never interacted in 1378 pairs per style, so their combinations factor into the product of single-feature behaviour. The higher-order checks (3000 random subsets per style, exhaustive 1024 subsets of the Italic letter group over 14 strings) found no anomaly beyond the pairwise table: no feature effect disappeared without a pairwise conflict explaining it, no glyph carried a suffix for a feature that was off, and no glyph count changed.

### Precedence table (runtime, both styles unless noted)

| Pair | Result | Comment |
| --- | --- | --- |
| cv01 + cv65 | cv65 wins on `&` and `&&` | cv65 is the more specific `&` style |
| cv01, cv62 or cv65 + ss11 | composed: `ampersand_equal.liga.cv01.ss11`, `question_equal.liga.cv62.ss11`, `ampersand_equal.liga.cv65.ss11` | no loss |
| cv67 + ss11 | cv67 wins on `|=`; on `||=` the ss11 form is dropped | ss11 `|=` and `||=` forms are lost |
| cv63 + cv64 | cv63 wins on `<=` | |
| cv63 + ss02 | cv63 wins on `<=` | the "broken" ss02 form is not drawn |
| cv64 + ss02 | cv64 wins on `<=`, `>=` | same |
| cv68 + ss01 | cv68 wins on `===` | same |
| cv03 + cv06 (Regular) | cv06 wins | both replace `i` |
| cv32, cv44, cv47 (Italic) | later number wins | all replace `f`; no combined glyphs |
| cv35 + cv46 (Italic) | cv46 wins | both replace `l` |
| cv35 + cv39 (Italic) | cv35 wins on `il`, `ill` | the cv39 `i` is lost in those ligatures; cv46 + cv39 composes |
| cv35 or cv46 + ss06 (Italic) | cv35/cv46 wins | plain `l` forms have no connected stroke left to break |
| ss12 + ss13 | ss12 wins | |
| ss12 or ss13 with a conflicting `lang` | locl form stays on letters the set does not cover | for example `lang=sr` with `ss12` gives `uni0431.loclSRB` + `uni0434.loclBGR` |
| any cvXX/zero + ss03 | ss03 wins inside tags | tag ligature replaces the letters |

Composed glyphs exist for cv31/cv33/cv39/cv46 with `al/ill` and for `cv32`/`cv44`/`cv47` with `ss06` (for example `a_l.liga.cv31.ss06`, `f_f.liga.cv44.ss06`).

Of these, the pairs where a requested "break" or "alternate" effect is silently dropped and a user could be surprised are `cv63`/`cv64`/`cv68` vs `ss02`/`ss01`, `cv35` vs `cv39`, and `cv67` vs `ss11`. They behave consistently at runtime. Since the B2 fix, frozen builds follow this table.

### Build-variant checks

Frozen vs runtime rasterised comparison over about 1000 strings, both styles. Results are from after the B1/B2 fix (commit db05fe89):

| Frozen build | Result |
| --- | --- |
| `--feat zero`, `ss03`, `ss07` to `ss11`, `ss01,ss11`, `cv67,ss11`, `cv63,cv64`, `ss02,cv64`, `ss01,cv68`, `cv01,cv65`, `cv03,cv06`, `cv33,cv39`, `ss01,zero,cv01,ss07` (also with `--apply-fea-file`), `cv35,cv46`, `--normal` | 0 visual mismatches against runtime (after the B1/B2 fix) |
| `--feat cv10` and all `cv*` | Regular `z`/`Z` and Italic `Z` differ by 14 to 21 px. Frozen outlines are overlap-removed single contours of the composite `z.cv10`, so this is an overlap removal artefact |
| `--feat cv35` (Italic) | 0 visual mismatches after the B10 fix |
| all `ss*` (Regular) | `~=` shows a 30 px difference in the default composite renderer. It comes from XOR rendering of overlapping components in the composite. The real difference was outline rounding, fixed with B14 |
| all `ss*`, `cv*` and `zero` (Cyrillic `ss12`/`ss13`) | `г`, `д`, `п` differ from runtime, see B15 |
| `--feat` with all features | union of the above |

`config.json` freeze states: `disable` removes the feature's rules and its tag from GSUB (toggling it at runtime does nothing); `enable` in `config.json` freezes the feature like `--feat`; `--feat cv01` and `--normal` override a `disable` in `config.json`; `"ligature": false` shapes identically to `--no-liga` (0 differences over the corpus).

## Variants built

default, noliga, normal, normal_noliga, notag, noinf, zero, stdzero, stdzero_zero, fea_file, fea_file_feat, fea_opts, w_narrow, w_slim, lh12, feat_all_ss, feat_all_cv, feat_all, noliga_feat, cv35_only, cv35_cv46, cfg_disable_all, cfg_disable_enable, cfg_ligfalse, normal_disable, and single or paired freezes for `ss03`, `ss07` to `ss11`, `cv10`, `cv63+cv64`, `ss01+ss11`, `ss01+cv68`, `ss02+cv64`, `cv01+cv65`, `cv67+ss11`, `cv03+cv06`, `cv33+cv39`.

## Reproducing

The harness lives outside the repository in `/projects/sandbox/audit` (shaping wrapper `hb.py`, corpus `common.py`, pairwise `d_pairs.py`, frozen-vs-runtime `h2_raster.py`, CLI matrix `k_cli.py`). Example of a build used above: `python build.py --format ttf --debug --no-cache --feat ss11`.
