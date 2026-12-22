# Google Fonts build and QA

Google Fonts preparation and QA are unified behind [`build.py`](../build.py) using `--googlefonts` and `--qa`.

From the repository root, run:

```sh
uv run build.py --googlefonts
uv run build.py --googlefonts --qa
```

- `--googlefonts` builds the checked-in [gftools recipe](../sources/config.yaml) and its UFO/Designspace sources. It does not read [`config.json`](../config.json). Passing font options such as `--width`, `--feat`, `--format`, `--least-styles`, or `--debug` is an error. Use the ordinary build for custom fonts.
- The recipe produces two variable fonts and sixteen styles each of TTF and OTF. The family, version, cmap and glyph data come from the sources. The sole post-processing step sets the fixed language metadata (`dlng=Latn`, `slng=Latn, Cyrl, Grek`).
- Build operations `--dry`, `--no-cache`, `--cleanup`, `--archive`, and `--qa` remain available. The dry run and build record identify the recipe rather than claiming that local font settings were used.
- `--qa` runs FontBakery's `check-googlefonts` profile (excluding `family/win_ascent_and_descent`) against the built variable fonts (including cached runs) and writes the markdown report to `fonts/report.md`. Warnings must be reviewed rather than automatically suppressed.

To check only the variable fonts, run `uv run build.py --format variable --no-nf --no-cn --qa` with no other CJK profiles enabled.

The release command synchronizes the embedded version in every UFO master referenced by the official recipe before building and tagging. The Designspace files reference those masters; they do not store the version.
