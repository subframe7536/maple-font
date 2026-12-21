# Maple Mono CJK Subsystem

The CJK subsystem converts a source CJK variable font into reusable Maple bases and merges those bases into release fonts. It has two workflows:

| Workflow             | Command                          | Output and cache                                                                                                                                                                                                           |
| -------------------- | -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Build reusable bases | `uv run task.py cjk --preset cn` | Writes `sources/cjk/<locale>/` variable bases, a variable digest/archive, optional static instances, a static digest, and a static archive. The standalone task always rebuilds the regular and italic variable bases.     |
| Build release fonts  | `uv run build.py --cjk cn`       | Merges selected profiles under `fonts/<LOCALE>/`, `fonts/NF-<LOCALE>/`, `fonts/Variable-<LOCALE>/`, or `fonts/Variable-NF-<LOCALE>/`; `--nf-mono` and `--nf-propo` use matching standalone directories and are local-only. |

The main pipeline tracks bases under `sources/cjk/` in `fonts/build-cache.json`. The global stage lifecycle is in [`../pipeline/README.md`](../pipeline/README.md), and the update/publish procedure is in [`../maintenance.md`](../maintenance.md).

## Static and variable output modes

The main pipeline's `cjk.variable` / `--cjk-variable` selects the release shape:

| Mode               | Per profile                                                                                        | Directory                                                                                                                                       | Use it when                                                                                   |
| ------------------ | -------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `static` (default) | Up to 16 TTFs: 8 weights, each regular and italic; `--debug`/`--least-styles` can reduce this set. | Plain: `fonts/<LOCALE>/`; NF: `fonts/NF-<LOCALE>/`, `fonts/NFMono-<LOCALE>/`, or `fonts/NFPropo-<LOCALE>/`.                                     | Consumers need installable instance fonts, AutoHint, or the smallest runtime feature surface. |
| `variable`         | Two TTFs: regular and italic `[wght]` files.                                                       | Plain: `fonts/Variable-<LOCALE>/`; NF: `fonts/Variable-NF-<LOCALE>/`, `fonts/Variable-NFMono-<LOCALE>/`, or `fonts/Variable-NFPropo-<LOCALE>/`. | Consumers need continuous weight variation and can use variable OpenType behavior.            |

The standalone task writes two preprocessed variable base files, regular and italic, plus `<locale>-base-variable.zip` and `variable-<locale>.sha256`. The variable archive contains exactly those two root-level TTFs, and both fonts must retain `fvar`. It also writes up to 16 static base instances unless `--vf-only` is set. The main pipeline reuses local variable files first, then validates the local variable archive or downloads and validates the matching `cjk-base` archive, before rebuilding from the original source.

## Plain and Nerd Font profiles

`nerd_font.enable` controls whether the main pipeline builds the NF base. `cjk.with_nerd_font` controls whether each selected CJK entry is eligible for an NF profile. When both are true, the normal selection is NF-CJK. `--cjk-both` adds the plain profile alongside NF-CJK; if NF is disabled, only the plain profile can be produced. The same rule is applied independently to every locale and every output mode.

The default NF profile uses `NF-*` and `Variable-NF-*` directories. `--nf-mono` and `--nf-propo` use `NFMono-*` / `Variable-NFMono-*` and `NFPropo-*` / `Variable-NFPropo-*` instead. Release jobs publish only the default NF locale packages; Mono and Propo CJK or variable builds remain supported for custom local builds but are not release targets.

## Hinting and cache controls

The global `use_hinted` setting, exposed by `--hinted` and `--no-hinted`, chooses the Latin static base and the NF static base used before a static CJK merge. It does not itself AutoHint the merged CJK files. The CJK-specific `cjk.use_hinted` setting controls a second step: after the final plain or NF CJK static fonts are instantiated or merged, it runs AutoHint on those files. These settings are independent; variable CJK outputs are not selected by either static AutoHint step.

Only `task.py cjk` writes release hashes and ZIPs. `build.py` records `<locale>-variable-base` and `<locale>-static-base` stages shared by plain and NF profiles. Verified preset assets are keyed by the committed digest. Generated instances track the variable inputs and instantiation settings. Static snapshots support subsets and retain other valid styles when new instances are added.

`--no-cache` bypasses prior build records but still accepts local preset assets verified against committed hashes. `cjk.clean_cache` forces a source rebuild for the selected entry, bypassing base files and archives. Profiles can share a base generated during the same invocation. Custom entries require matching build records to reuse generated files.

## Source and fallback order

For a main-pipeline static merge, the actual resolution order is:

1. **Valid local static directory.** Check the requested styles against the manifest. On a miss, verify the complete preset directory against its committed digest and adopt all styles.
2. **Valid local static archive.** If the directory cache is unavailable, check `<config.output.dir>/<config.output.archive_name>` and then the current working directory for the configured archive (CN: `sources/cjk/cn/cn-base-static.zip` or `./cn-base-static.zip`), validate it, and extract it before considering any network source.
3. **Local variable bases.** Check the manifest or verify the pair against its committed digest, then instantiate missing styles.
4. **Valid local variable archive.** Check `<config.output.dir>/<config.output.variable_archive_name>` and then the current working directory for the configured archive, validate and install it, and instantiate the requested styles.
5. **Remote static archive.** Download `https://github.com/subframe7536/maple-font/releases/download/cjk-base/<locale>-base-static.zip`, validate the digest and required members, and replace the directory atomically.
6. **Remote variable archive.** If the local variable archive is unavailable or invalid and the locale has a matching `cjk-base` variable archive, download `https://github.com/subframe7536/maple-font/releases/download/cjk-base/<locale>-base-variable.zip`, validate its two exact members, `fvar` tables, ZIP integrity, and committed variable hash, then instantiate the requested static styles.
7. **Source rebuild.** If the remote variable archive is unavailable or invalid, resolve the configured sources/download and rebuild the regular and italic variable bases with `vf_only=True`, then instantiate and validate the static styles.

Variable mode follows the same order with the static steps omitted. Generated instances and variable pairs are staged before installation; failed swaps roll back the batch. Source downloads are validated for variable axes and outline format before installation. Managed inputs use `.maple-downloads/` next to `source.path`: the URL and archive member select a cache entry, and builds read an immutable path for the verified bytes. An existing file at `source.path` can seed that cache only if it matches `source.download.sha256`. Omit `download` (or pass `--source`) to use a manually supplied font directly.

## System shape

```mermaid
flowchart LR
    INPUT["preset / JSON / CLI"] --> RESOLVE["config.py / cli.py\nCJKBuildConfig"]
    RESOLVE --> SOURCE{"verified input available?"}
    SOURCE -->|yes| VF["regular + italic variable bases"]
    SOURCE -->|no| DOWNLOAD["download and atomically install source"]
    DOWNLOAD --> VF
    REMOTE["validated cjk-base variable ZIP"] --> VF
    VF --> STATIC["optional static bases\n+ digest + archive"]
    VF --> MERGE_VF["main pipeline variable merge"]
    STATIC --> MERGE_STATIC["main pipeline static merge"]
    MERGE_VF --> RELEASE["fonts/Variable-* outputs"]
    MERGE_STATIC --> RELEASE_STATIC["fonts/* outputs"]
```

## Ownership map

| Module                                    | Responsibility                                                                                                      |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `config/models.py`, `config/parser.py`    | Typed CJK configuration, Unicode presets, JSON parsing, validation and serialization.                               |
| `cli.py`                                  | CJK CLI arguments and direct-CLI overrides.                                                                         |
| `masters.py`                              | Unicode override, axis parsing, source master validation, and stable master ordering.                               |
| `paths.py`                                | Locale validation plus derived output, naming, temporary, and config-relative paths.                                |
| `presets.py`                              | Built-in CN, JP, TC, and KR metadata and config loading.                                                            |
| `source.py`                               | Source validation, subsetting, outline/metric transforms, CFF2 conversion, and source-master preparation.           |
| `instances.py`                            | Variable, master, italic, and static instance jobs; worker font cache; and weight-instance mapping.                 |
| `postprocess.py`                          | Variable/static naming, table cleanup, metric finalization, and Name ID management.                                 |
| `builder/runner.py`                       | Standalone CJK build orchestration, executor lifecycle, output hashes and archives.                                 |
| `builder/static.py`                       | Map feature weights onto variable bases and submit static instance jobs for the selected styles.                    |
| `assets.py`                               | Verified local/remote static and variable base archive installation.                                                |
| `resolver.py`                             | Main-build fallback order: cached static base, installed archive, variable base, then source rebuild.               |
| `outlines.py`                             | Glyph command replay, compatibility checks, and CFF/CFF2-to-glyf conversion.                                        |
| `variable.py`                             | Variable-font loading, master merging, `gvar` construction, italic transforms, and table cleanup.                   |
| `cache.py`                                | Static-directory and variable-file digest creation, archive validation, and cache checks for standalone CJK assets. |
| `static.py`                               | Main-build CJK static naming, metrics, metadata, feature application, and width processing.                         |
| `pipeline/stages/cjk.py`, `pipeline/cjk/` | Select missing profiles and merge CJK bases with Maple and Nerd Font outputs.                                       |
| `config/runtime.py`                       | Resolved paths, immutable runtime choices, and mutable upstream-output flags for the main build.                    |
| `task/cjk.py`                             | Register `task.py cjk` and dispatch preset, JSON, or direct-CLI builds.                                             |

## Generated layout

For `locale_name: "CN"`, the resolver derives these names; other locales follow the same rule:

| Path                                            | Meaning                                               |
| ----------------------------------------------- | ----------------------------------------------------- |
| `sources/cjk/cn/config-cn.json`                 | Built-in source configuration.                        |
| `sources/cjk/cn/MapleMono-CN-VF.ttf`            | Regular generated variable base.                      |
| `sources/cjk/cn/MapleMono-CN-Italic-VF.ttf`     | Italic generated variable base.                       |
| `sources/cjk/cn/variable-cn.sha256`             | Digest of only the regular and italic variable bases. |
| `sources/cjk/cn/cn-base-variable.zip`           | Regenerated regular/italic variable-base archive.     |
| `sources/cjk/cn/static/MapleMonoCN-<Style>.ttf` | Named static CJK base instance.                       |
| `sources/cjk/cn/static-cn.sha256`               | Digest of the static directory contents.              |
| `sources/cjk/cn/cn-base-static.zip`             | Regenerated static-base archive.                      |
| `sources/cjk/variable-source/`                  | Cached source and Maple feature/metadata font inputs. |

These are generated artifacts. Edit the JSON config or generator, then rebuild; never patch a generated font or archive by hand.

## Configuration and source phases

The public JSON surface is intentionally small: `locale_name`, `language`, `freeze_feature`, `narrowed_glyph_width_config`, `source`, `unicode`, and `transform`.

- `language` optionally sets the OpenType `meta` table ScriptLangTag string written to both `slng` and `dlng` when `cjk.fix_meta_table` is enabled (can be overridden by `--cjk-lang` in `build.py`).
- `freeze_feature` optionally enables one OpenType feature in generated static CJK fonts.
- `narrowed_glyph_width_config` optionally overrides the default `1000` narrowed advance width per Unicode range during static `--cjk-narrow` builds (`1` to full CJK advance width, `1200` by default; for example, `900` for Hangul in `config-kr.json`; later rules override earlier ones on overlap or shared glyphs, and unmapped single-substitution GSUB alternates (LookupType 1 / Extension wrapping Type 1, such as `cv99`, `locl`, `cpct`) inherit their source glyph's target width; other GSUB lookup types are out of scope).
- Output layout, naming, feature font, temporary paths, and outline mode are derived or fixed by the builder.

```json
{
  "$schema": "./cjk_schema.json",
  "locale_name": "HK",
  "language": "Latn, Hant",
  "freeze_feature": "cv99",
  "narrowed_glyph_width_config": [
    {
      "width": 900,
      "ranges": ["0xAC00-0xD7A3"]
    }
  ],
  "source": {
    "path": "MyCJK-VF.ttf",
    "masters": {
      "100": { "wght": 200 },
      "400": { "wght": 400 },
      "800": { "wght": 900 }
    }
  }
}
```

Whether supplied locally or downloaded, the source must be a variable font with `fvar` and exactly one outline format, `glyf` or `CFF2`. Optional configuration controls downloads, dropped tables, Unicode ranges and encoding filters, feature-codepoint exclusions, and width/scale/translation/italic transforms. CLI values override loaded config; inspect all options with `uv run task.py cjk --help`.

The build phases are source resolution, Unicode subsetting, 100/400/800 master preparation, outline normalization, variable-base generation, optional static instantiation, and finally main-pipeline merging. CFF2 sources are converted to compatible `glyf` masters before static or variable merge work.

## Built-in presets and validation

| Preset | Config                          | Source outline | Output directory |
| ------ | ------------------------------- | -------------- | ---------------- |
| CN     | `sources/cjk/cn/config-cn.json` | `glyf`         | `sources/cjk/cn` |
| JP     | `sources/cjk/jp/config-jp.json` | `CFF2`         | `sources/cjk/jp` |
| TC     | `sources/cjk/tc/config-tc.json` | `glyf`         | `sources/cjk/tc` |
| KR     | `sources/cjk/kr/config-kr.json` | `glyf`         | `sources/cjk/kr` |

For focused checks and the CJK base update procedure, see [`../maintenance.md`](../maintenance.md). Avoid a full CJK build unless source download, outline conversion, or generated artifacts are part of the requested change.

### Download verification and mirrors

`source.download.sha256` pins the bytes of the extracted font. When updating a preset, verify the new font and update its digest. The official TC and KR presets use the same upstream file, so update their pins together.

For a prefix proxy, set `github_mirror` to a template such as `https://proxy.example/{url}`. This preserves the complete original GitHub release, raw content or API URL. A plain mirror host retains the existing release and raw path rewriting behavior.
