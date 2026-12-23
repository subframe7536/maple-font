# Google Fonts build and QA

Google Fonts preparation and QA are unified behind [`build.py`](../build.py) using `--googlefonts` and `--qa`.

From the repository root, run:

```sh
uv run build.py --googlefonts
uv run build.py --googlefonts --qa
```

- `--googlefonts` builds the checked-in [gftools recipe](../sources/config.yaml) and its UFO/Designspace sources. It does not read [`config.json`](../config.json). Passing font options such as `--width`, `--feat`, `--format`, `--least-styles`, or `--debug` is an error. Use the ordinary build for custom fonts.
- The recipe produces two variable fonts and sixteen styles each of unhinted static TTF and static CFF OTF. It does not build webfonts, separate AutoHint outputs, Nerd Fonts, or CJK variants. The family, version, cmap and glyph data come from the sources. The sole post-processing step sets the fixed language metadata (`dlng=Latn`, `slng=Latn, Cyrl, Grek`).
- Build operations `--dry`, `--no-cache`, `--archive`, and `--qa` remain available. `--googlefonts` always ignores the build and compiler caches, builds and validates all outputs in a temporary staging directory, atomically invalidates only ordinary cache records whose recorded output file paths change, and then atomically replaces those target files without deleting unrelated normal cache, other families, CJK/NF outputs, or existing archives. The dry run and build record identify the recipe rather than claiming that local font settings were used.
- `--qa` runs FontBakery's `check-googlefonts` profile (excluding `family/win_ascent_and_descent`) against the built variable fonts and writes the markdown report to `fonts/report.md`. Warnings must be reviewed rather than automatically suppressed.

To check only the variable fonts, run `uv run build.py --format variable --no-nf --no-cn --qa` with no other CJK profiles enabled.

## Embedded font version

The font version comes from `versionMajor` and `versionMinor` in each referenced UFO’s `fontinfo.plist`. The Designspace files point to those UFOs and do not store a version. Editing `config.json` alone does not change the version emitted by gftools in this mode.

[`task.py release`](../scripts/maintenance.md#create-a-maple-mono-release) synchronizes `config.json` and all six referenced UFO masters before generating release assets and tagging. For example, `versionMajor=8` and `versionMinor=5` produce `Version 8.005`.
