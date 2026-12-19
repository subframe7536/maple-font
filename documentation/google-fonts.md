# Google Fonts build and QA

Google Fonts preparation and QA are unified behind [`build.py`](../build.py) using `--googlefonts` and `--qa`.

From the repository root, run:

```sh
uv run build.py --googlefonts
uv run build.py --googlefonts --qa
```

- `--googlefonts` selects the `variable,ttf,otf` output formats, applies Google Fonts compilation and metadata normalization (`meta`, `prep`/`gasp` smart-dropout, `STAT`, `fvar` instance spacing, `nameID 25`, `head.fontRevision`), and disables Nerd Font, CJK, WOFF2, and AutoHint outputs even if enabled in [`config.json`](../config.json), while preserving font design customizations (such as `--normal`, `--width`, `--line-height`, or `--feat`).
- `--qa` runs FontBakery's `check-googlefonts` profile (excluding `family/win_ascent_and_descent`) against the built variable fonts (including cached runs) and writes the markdown report to `fonts/report.md`. Warnings must be reviewed rather than automatically suppressed.
