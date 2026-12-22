# Google Fonts build and QA

Google Fonts preparation and QA are unified behind [`build.py`](../build.py) using `--googlefonts` and `--qa`.

From the repository root, run:

```sh
uv run build.py --googlefonts
uv run build.py --googlefonts --qa
```

- `--googlefonts` selects the `variable,ttf,otf` delivery formats, disables Nerd Font, CJK, WOFF2, and AutoHint (even if enabled in [`config.json`](../config.json)), and skips Maple's custom post-processing so outputs match `gftools builder sources/config.yaml`. Design customizations such as `--normal`, `--width`, `--line-height` and `--feat` still apply.
- `--qa` runs FontBakery's `check-googlefonts` profile (excluding `family/win_ascent_and_descent`) against the built variable fonts (including cached runs) and writes the markdown report to `fonts/report.md`. Warnings must be reviewed rather than automatically suppressed.

To check only the variable fonts, run `uv run build.py --format variable --no-nf --no-cn --qa` with no other CJK profiles enabled.
