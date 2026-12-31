# `build.py` CLI

`build.py` builds Maple Mono from source. For ordinary builds, command-line options take precedence over [`config.json`](../config.json); `--googlefonts` bypasses this file. Install the dependencies, then run `python build.py --help` (or `uv run build.py --help`) to print this reference. Invalid options or `config.json` values print one error line and exit with status 2, without a traceback.

```text
usage: build.py [-h] [-v] [-d] [--debug] [-n] [--standard-zero |
                --no-standard-zero] [--legacy-thin-weight-class |
                --no-legacy-thin-weight-class] [--feat FEAT]
                [--disable-feat DISABLE_FEAT] [--apply-fea-file] [--hinted |
                --no-hinted] [--liga | --no-liga] [--infinite-arrow |
                --no-infinite-arrow] [--remove-tag-liga |
                --no-remove-tag-liga] [--line-height LINE_HEIGHT]
                [--width {default,narrow,slim}] [--format FORMATS]
                [--least-styles] [--no-cache] [--archive] [--googlefonts]
                [--qa] [--nf | --no-nf] [--nf-mono | --no-nf-mono]
                [--nf-propo | --no-nf-propo] [--nf-variable |
                --no-nf-variable] [--font-patcher | --no-font-patcher]
                [--cjk CJK] [--cjk-variable | --no-cjk-variable]
                [--cjk-narrow | --no-cjk-narrow] [--cjk-lang CJK_LANG]
                [--cjk-scale-factor CJK_SCALE_FACTOR]
                [--cjk-scale-punctuation-factor CJK_SCALE_PUNCTUATION_FACTOR]
                [--cjk-both] [--cjk-hinted | --no-cjk-hinted] [--cn | --no-cn]
                [--cn-narrow] [--cn-scale-factor CN_SCALE_FACTOR] [--cn-both]

Builder and optimizer for Maple Mono

options:
  -h, --help            show this help message and exit
  -v, --version         show program's version number and exit
  -d, --dry             Output config and exit
  --debug               Use a fast debug build: add `Debug`, enable debug
                        logging, build Regular/Italic only, and skip
                        OTF/WOFF2/Nerd Font outputs (even with `--nf`;
                        `--format otf` or `woff2` alone is an error)

Feature Options:
  -n, --normal          Use normal preset, just like `JetBrains Mono` with
                        slashed zero
  --standard-zero       Use standard zero semantics: default dotted zero and
                        slashed zero when `zero` is enabled
  --no-standard-zero    Do not use standard zero semantics (default)
  --legacy-thin-weight-class
                        Use legacy weight class values (250/275 instead of
                        100/200) for Thin and ExtraLight static fonts to work
                        around GDI fake-bold in JetBrains IDEs on Windows
  --no-legacy-thin-weight-class
                        Do not use legacy weight class values (default)
  --feat FEAT           Enable and freeze the listed features, split by `,`
                        (e.g. `--feat zero,cv01,ss07,ss08`); names are
                        lowercase feature tags; contextual rules are enabled
                        through `calt`
  --disable-feat DISABLE_FEAT
                        Disable the listed features, split by `,` (e.g.
                        `--disable-feat cv01,cv35`); overrides `--normal`,
                        `--feat`, and `config.json`
  --apply-fea-file      Apply matching
                        `sources/features/{regular,italic}{_cn,}.fea` to
                        static and variable fonts; the files are used as they
                        are, so `--remove-tag-liga`, `--no-infinite-arrow` and
                        the Italic calt removal of `--normal` have no effect
  --hinted              Use hinted font as base font in NF / CJK / NF-CJK
                        (default)
  --no-hinted           Use unhinted font as base font in NF / CJK / NF-CJK
  --liga                Preserve all the ligatures (default)
  --no-liga             Remove all the ligatures
  --infinite-arrow      Add infinite arrow ligature support (default)
  --no-infinite-arrow   Do not add infinite arrow ligature support
  --remove-tag-liga     Remove plain text tag ligatures like `[TODO]`
  --no-remove-tag-liga  Keep plain text tag ligatures like `[TODO]` (default)
  --line-height LINE_HEIGHT
                        Scale factor for line height (e.g., 1.1)
  --width {default,narrow,slim}
                        Set glyph width: default (600), narrow (550), slim
                        (500)

Build Options:
  --format FORMATS      Select requested output formats as a comma-separated
                        list: variable,ttf,ttf-autohint,otf,woff2
  --least-styles        Only build Regular / Bold / Italic / BoldItalic style
  --no-cache            Disable build cache and rebuild all requested outputs
  --archive             Archive each existing non-JSON output directory with
                        config and license
  --googlefonts         Build the fixed Google Fonts recipe; ignore
                        config.json and reject font customization options
  --qa                  Run Fontspector Google Fonts QA on the built variable
                        fonts and write fonts/report.md

Nerd Font Options:
  --nf, --nerd-font     Build Nerd-Font version
  --no-nf, --no-nerd-font
                        Do not build the Nerd-Font version (default)
  --nf-mono             Make Nerd Font icons' width fixed
  --no-nf-mono          Do not make Nerd Font icons' width fixed
  --nf-propo            Make Nerd Font icons' width variable, override `--nf-
                        mono`
  --no-nf-propo         Do not make Nerd Font icons' width variable
  --nf-variable         Build Nerd Font as a variable font
  --no-nf-variable      Build Nerd Font as static fonts (default)
  --font-patcher        Force the use of Nerd Font Patcher to build NF format
  --no-font-patcher     Do not force the use of Nerd Font Patcher (default)

CJK Options:
  --cjk CJK             Build Maple Mono + CJK extended fonts for locales: cn,
                        jp, tc, kr. Repeat or use comma-separated values.
  --cjk-variable        Persist CJK-extended output as merged variable fonts.
  --no-cjk-variable     Persist CJK-extended output as static fonts (default).
  --cjk-narrow          Apply narrow CJK spacing to the selected locales.
  --no-cjk-narrow       Do not apply narrow CJK spacing (default).
  --cjk-lang CJK_LANG   Override OpenType meta table slng/dlng tags for
                        selected CJK locales.
  --cjk-scale-factor CJK_SCALE_FACTOR
                        Scale factor for selected CJK locales. Format:
                        <factor> or <width_factor>,<height_factor>.
  --cjk-scale-punctuation-factor CJK_SCALE_PUNCTUATION_FACTOR
                        Scale factor for fullwidth punctuation glyphs in
                        selected CJK locales. Format: <factor> or
                        <width_factor>,<height_factor>.
  --cjk-both            When Nerd Font is enabled, build both NF CJK and non-
                        NF CJK outputs.
  --cjk-hinted          Auto-hint final static CJK fonts.
  --no-cjk-hinted       Do not auto-hint final static CJK fonts (default).

Deprecated CN Options:
  --cn                  Deprecated alias for `--cjk cn`.
  --no-cn               Deprecated alias for removing `cn` from the selected
                        CJK locales.
  --cn-narrow           Deprecated alias for `--cjk-narrow` when targeting
                        `cn`; conflicts with `--no-cjk-narrow`.
  --cn-scale-factor CN_SCALE_FACTOR
                        Deprecated alias for `--cjk-scale-factor` when
                        targeting `cn`; conflicts with a different `--cjk-
                        scale-factor`.
  --cn-both             Deprecated alias for `--cjk-both`.
```
