#!/usr/bin/env python3
"""Build website font assets dynamically by scanning rendered source characters.

- Copies Maple Mono variable Latin WOFF2 fonts into `website/public/fonts/`.
- Builds per-locale CJK Variable Font subsets (`cjk-zh-cn.css`, `cjk-zh-tw.css`,
  `cjk-ja.css`, `cjk-ko.css`) from `sources/cjk/{cn,tc,jp,kr}/MapleMono-*-VF.ttf`.
  - Normal VF subsets include all CJK/extended codepoints in that locale's i18n file.
  - Italic VF subsets include codepoints used in italic locale UI strings
    (hero slogan, design captions, and footer license).
- Builds tiny regional shared subsets (`cjk-shared.css`) for non-i18n UI elements
  that appear on every page (header language switcher, 2:1 alignment showcase,
  table samples, and `cv96`-`cv99` feature samples).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from contextlib import chdir
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools import subset
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont

WEBSITE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = WEBSITE_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.cjk.archive import variable_paths
from scripts.cjk.assets import CJKBaseArchiveStore
from scripts.cjk.feature_filter import CNFeatureFilter
from scripts.config.base import CJKCommonBuildOptions, CJKLocaleSelection
from scripts.config.cjk import build_cjk_entries
from scripts.feature.compiler import generate_fea_string_cn_only
from scripts.font_ops.conversion import convert_to_web
from scripts.pipeline.main import main as build_main
from scripts.task.release import RELEASE_VARIABLE_WIDTHS, format_woff2_name
from scripts.utils.downloads import github_mirror_from_config

OUT_DIR = WEBSITE_DIR / "public" / "fonts"
CACHE_PATH = OUT_DIR / ".build-cache.json"
CACHE_VERSION = 1
VF_SRC_DIR = REPO_ROOT / "woff2" / "variable"
CJK_SRC_ROOT = REPO_ROOT / "sources" / "cjk"
NF_SRC_DIR = REPO_ROOT / "sources"
I18N_DIR = WEBSITE_DIR / "src" / "i18n"

NF_PREVIEW_CODEPOINTS: tuple[int, ...] = (0xEA83, 0xEAE9, 0xEA85, 0xEA68, 0xEA84)
NF_TERMINAL_CODEPOINTS: tuple[int, ...] = (
    0xE0A0,  # git-branch-pl
    0xE0B0,  # pl-right
    0xE0B2,  # pl-left
    0xE0B4,  # pl-round-r
    0xE0B6,  # pl-round-l
    0xE606,  # python
    0xE609,  # markdown
    0xE60B,  # json
    0xE628,  # typescript
    0xE6AE,  # neovim
    0xE7A8,  # rust
    0xEA6C,  # warning
    0xEA74,  # info
    0xEA87,  # error
    0xF002,  # search
    0xF005,  # star
    0xF00C,  # check
    0xF013,  # settings
    0xF017,  # clock
    0xF023,  # lock
    0xF07B,  # folder-nf
    0xF07C,  # folder-open
    0xF15C,  # file-text
    0xF179,  # apple
    0xF17A,  # windows
    0xF17C,  # linux
    0xF308,  # docker
)
NF_VARIANT_EXTRA_CODEPOINTS: tuple[int, ...] = (
    0xF023,
    0xF07B,  # folder-nf
    0xE628,  # typescript
    0xE0A0,  # git-branch-pl
    0xE7A8,  # rust
)
NF_PREVIEW_SPECS: tuple[tuple[str, str, tuple[int, ...]], ...] = (
    (
        "MapleMono-NF-Base.ttf",
        "MapleMono-NF-preview.woff2",
        NF_PREVIEW_CODEPOINTS + NF_TERMINAL_CODEPOINTS,
    ),
    (
        "MapleMono-NF-Base-Mono.ttf",
        "MapleMono-NF-Mono-preview.woff2",
        NF_PREVIEW_CODEPOINTS + NF_VARIANT_EXTRA_CODEPOINTS,
    ),
    (
        "MapleMono-NF-Base-Propo.ttf",
        "MapleMono-NF-Propo-preview.woff2",
        NF_PREVIEW_CODEPOINTS + NF_VARIANT_EXTRA_CODEPOINTS,
    ),
)
CN_CV9X_VF_SRC = CJK_SRC_ROOT / "cn" / "MapleMono-CN-VF.ttf"
CN_CV9X_LATIN_SRC = VF_SRC_DIR / "MapleMono[wght]-VF.woff2"
CN_CV9X_OUT = "MapleMono-CN-cv9x-preview.woff2"
CN_CV9X_CODEPOINTS: list[int] = sorted(
    (
        # cv95 sample glyphs (matching PLAYGROUND_TEXT_PRESETS.features)
        0x2160,  # Roman numeral one
        0x2161,  # Ⅱ
        0x216B,  # Ⅻ
        0x2170,  # small Roman numeral one
        0x2171,  # ⅱ
        0x217B,  # ⅻ
        0x24EA,  # ⓪
        0x2460,  # ①
        0x2473,  # ⑳
        0x2474,  # ⑴
        0x2475,  # ⑵
        0x2487,  # ⒇
        0x2488,  # ⒈
        0x2489,  # ⒉
        0x249B,  # ⒛
        0x249C,  # ⒜
        0x249D,  # ⒝
        0x24B5,  # ⒵
        0x24B6,  # Ⓐ
        0x24B7,  # Ⓑ
        0x24CF,  # Ⓩ
        0x24D0,  # ⓐ
        0x24D1,  # ⓑ
        0x24E9,  # ⓩ
        0x24FF,  # ⓿
        0x24EB,  # ⓫
        0x24F4,  # ⓴
        0x24F5,  # ⓵
        0x24F6,  # ⓶
        0x24FE,  # ⓾
        0x278A,  # ➊
        0x278B,  # ➋
        0x2793,  # ➓
        0x3248,  # ㉈
        0x3249,  # ㉉
        0x324F,  # ㉏
        0x201C,  # “
        0x201D,  # ”
        0x2018,  # left single quotation mark
        0x2019,  # right single quotation mark
        0x2026,  # …
        0x2014,  # —
        0xFF0C,  # fullwidth comma
        0x3002,  # 。
        0x3001,  # 、
        0xFF1B,  # fullwidth semicolon
        0xFF1A,  # fullwidth colon
        0xFF01,  # fullwidth exclamation mark
        0xFF1F,  # fullwidth question mark
    )
)

SCAN_PATHS = (
    WEBSITE_DIR / "src",
    WEBSITE_DIR / "App.tsx",
    WEBSITE_DIR / "Document.tsx",
)
SCAN_SUFFIXES = {".ts", ".tsx", ".css", ".json"}

VF_FILES = (
    "MapleMono[wght]-VF.woff2",
    "MapleMono-Italic[wght]-VF.woff2",
    "MapleMonoNR[wght]-VF.woff2",
    "MapleMonoNR-Italic[wght]-VF.woff2",
    "MapleMonoSL[wght]-VF.woff2",
    "MapleMonoSL-Italic[wght]-VF.woff2",
)

# (i18n filename stem, url slug, sources/cjk subdir, font file prefix, CSS family suffix)
LOCALE_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("zh-CN", "zh-cn", "cn", "CN", "CN"),
    ("zh-TW", "zh-tw", "tc", "TC", "TC"),
    ("ja", "ja", "jp", "JP", "JP"),
    ("ko", "ko", "kr", "KR", "KR"),
)

LOCALE_CODE_TO_REGION: dict[str, str] = {
    "zh-CN": "cn",
    "zh-TW": "tc",
    "ja": "jp",
    "ko": "kr",
    "CN": "cn",
    "TC": "tc",
    "JP": "jp",
    "KR": "kr",
}

ITALIC_FIELD_RE = re.compile(
    r"(?:slogan(?:Prefix|Agent|Suffix)|caption(?:Il1|0Oo|RnM)|license)\s*:\s*['\"]([^'\"]*)['\"]"
)
ALIGNMENT_ROW_RE = re.compile(
    r"code:\s*'(CN|TC|JP|KR)'.*?cells:\s*\[([^\]]*)\]",
    re.DOTALL,
)
CJK_SCENE_BLOCK_RE = re.compile(
    r"export const CJK_MIXED_SCENES\b.*?=\s*\{(.*?)\n\}",
    re.DOTALL,
)
CHOOSE_SAMPLES_BLOCK_RE = re.compile(
    r"export const CHOOSE_PREVIEW_SAMPLES\b.*?=\s*\{(.*)\n\}",
    re.DOTALL,
)
CHOOSE_REGION_BLOCK_RE = re.compile(
    r"^  (cn|tc|jp|kr):\s*\{(.*?)^  \},",
    re.DOTALL | re.MULTILINE,
)
CJK_REGION_BLOCK_RE = re.compile(
    r"^\s*(cn|tc|jp|kr):\s*\{(.*?)^\s*\},",
    re.DOTALL | re.MULTILINE,
)
PG_SAMPLES_BLOCK_RE = re.compile(
    r"export const PLAYGROUND_LOCALIZED_SAMPLES\b.*?=\s*\{(.*?)\n\}",
    re.DOTALL,
)
PG_LOCALE_SAMPLE_RE = re.compile(
    r"^\s*'?(zh-CN|zh-TW|ja|ko)'?:\s*`(.*?)`,",
    re.DOTALL | re.MULTILINE,
)
LOCALE_OPT_RE = re.compile(
    r"code:\s*'(zh-CN|zh-TW|ja|ko)'[^}]*?short:\s*'([^']*)'[^}]*?label:\s*'([^']*)'",
    re.DOTALL,
)
FEATURE_SAMPLE_RE = re.compile(
    r"id:\s*'(cv9\d)'.*?sample:\s*'([^']*)'",
    re.DOTALL,
)


def is_cjk_or_extended(ch: str) -> bool:
    cp = ord(ch)
    if cp < 0x80:
        return False
    if 0xD800 <= cp <= 0xDFFF or 0xE000 <= cp <= 0xF8FF:
        return False
    return (
        0x3000 <= cp <= 0x303F  # CJK Symbols and Punctuation
        or 0x3040 <= cp <= 0x30FF  # Hiragana & Katakana
        or 0x3400 <= cp <= 0x4DBF  # CJK Extension A
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
        or 0xAC00 <= cp <= 0xD7AF  # Hangul Syllables
        or 0xF900 <= cp <= 0xFAFF  # CJK Compatibility Ideographs
        or 0xFF00 <= cp <= 0xFFEF  # Halfwidth and Fullwidth Forms
        or 0x2010 <= cp <= 0x2027  # General quotes / dashes / ellipsis
    )


def collect_codepoints(text: str) -> set[int]:
    return {ord(ch) for ch in text if is_cjk_or_extended(ch)}


def scan_locale_codepoints(i18n_stem: str) -> tuple[list[int], list[int]]:
    path = I18N_DIR / f"{i18n_stem}.ts"
    if not path.exists():
        return [], []
    content = path.read_text(encoding="utf-8")
    all_cps = sorted(collect_codepoints(content))
    italic_cps: set[int] = set()
    for match in ITALIC_FIELD_RE.finditer(content):
        italic_cps.update(collect_codepoints(match.group(1)))
    return all_cps, sorted(italic_cps)


def _log(message: str) -> None:
    sys.stdout.write(f"{message}\n")


def _warn(message: str) -> None:
    sys.stderr.write(f"[warn] {message}\n")


def classify_shared_line(line: str, ch: str) -> str:
    cp = ord(ch)
    if 0xAC00 <= cp <= 0xD7AF:
        return "kr"
    if 0x3040 <= cp <= 0x30FF:
        return "jp"
    if (
        "繁中" in line
        or "昭源" in line
        or "'TC'" in line
        or "'tc'" in line
        or ("TC" in line and "繁" in line)
    ):
        return "tc"
    if "日本語" in line or "源泉" in line or "'JP'" in line or "'jp'" in line:
        return "jp"
    if "한국어" in line or "'KR'" in line or "'kr'" in line:
        return "kr"
    if "简中" in line or "文渊" in line or "'CN'" in line or "'cn'" in line:
        return "cn"
    return "cn"


def scan_shared_codepoints() -> dict[str, list[int]]:
    buckets: dict[str, set[int]] = {"cn": set(), "tc": set(), "jp": set(), "kr": set()}
    consumed_files: set[Path] = set()

    # Canvas chooses a specific regional family, so collect its glyphs explicitly
    # instead of relying on the line-based classifier.
    hero_glyphs_path = WEBSITE_DIR / "src" / "data" / "hero-cjk-glyphs.json"
    hero_glyphs = json.loads(hero_glyphs_path.read_text(encoding="utf-8"))
    for region, glyphs in hero_glyphs.items():
        buckets[LOCALE_CODE_TO_REGION[region]].update(collect_codepoints(glyphs))
    consumed_files.add(hero_glyphs_path.resolve())

    # 1. Exact regional rows in CjkSection (samples.ts)
    samples_path = WEBSITE_DIR / "src" / "data" / "samples.ts"
    if samples_path.exists():
        text = samples_path.read_text(encoding="utf-8")
        for match in ALIGNMENT_ROW_RE.finditer(text):
            region = LOCALE_CODE_TO_REGION[match.group(1)]
            buckets[region].update(collect_codepoints(match.group(2)))
        # Regional CJK mixed-layout scenes (Markdown table, terminal, code, punctuation)
        scene_block_match = CJK_SCENE_BLOCK_RE.search(text)
        if scene_block_match:
            for region_match in CJK_REGION_BLOCK_RE.finditer(
                scene_block_match.group(1)
            ):
                region = region_match.group(1)
                buckets[region].update(collect_codepoints(region_match.group(2)))
        # Regional Playground default samples
        pg_block_match = PG_SAMPLES_BLOCK_RE.search(text)
        if pg_block_match:
            for pg_match in PG_LOCALE_SAMPLE_RE.finditer(pg_block_match.group(1)):
                region = LOCALE_CODE_TO_REGION[pg_match.group(1)]
                buckets[region].update(collect_codepoints(pg_match.group(2)))
        # Regional /choose preview samples (agent, markdown, code, terminal)
        choose_block_match = CHOOSE_SAMPLES_BLOCK_RE.search(text)
        if choose_block_match:
            for region_match in CHOOSE_REGION_BLOCK_RE.finditer(
                choose_block_match.group(1)
            ):
                region = region_match.group(1)
                buckets[region].update(collect_codepoints(region_match.group(2)))
        # Remaining CJK lines in samples.ts (e.g. markdown table labels, Latin-only preview)
        without_rows = PG_SAMPLES_BLOCK_RE.sub(
            "",
            CJK_SCENE_BLOCK_RE.sub("", ALIGNMENT_ROW_RE.sub("", text)),
        )
        without_rows = CHOOSE_SAMPLES_BLOCK_RE.sub(
            lambda m: CHOOSE_REGION_BLOCK_RE.sub("", m.group(1)),
            without_rows,
        )
        for line in without_rows.splitlines():
            for ch in line:
                if is_cjk_or_extended(ch):
                    buckets[classify_shared_line(line, ch)].add(ord(ch))
        consumed_files.add(samples_path.resolve())

    # 2. Language switcher labels in src/i18n/index.tsx
    i18n_index = I18N_DIR / "index.tsx"
    if i18n_index.exists():
        text = i18n_index.read_text(encoding="utf-8")
        for match in LOCALE_OPT_RE.finditer(text):
            region = LOCALE_CODE_TO_REGION[match.group(1)]
            buckets[region].update(collect_codepoints(match.group(2)))
            buckets[region].update(collect_codepoints(match.group(3)))
        consumed_files.add(i18n_index.resolve())

    # 3. OpenType CJK feature samples (cv96-cv98 -> cn, cv99 -> tc)
    features_path = WEBSITE_DIR / "src" / "data" / "features.ts"
    if features_path.exists():
        text = features_path.read_text(encoding="utf-8")
        for match in FEATURE_SAMPLE_RE.finditer(text):
            feat_id = match.group(1)
            region = "tc" if feat_id == "cv99" else "cn"
            buckets[region].update(collect_codepoints(match.group(2)))
        consumed_files.add(features_path.resolve())

    # 4. Any non-Latin chars present in en.ts (e.g. testimonial author names like 北雁云依)
    # and Han characters in ko.ts missing from the KR base font belong in shared CN.
    en_file = (I18N_DIR / "en.ts").resolve()
    if en_file.exists():
        for ch in en_file.read_text(encoding="utf-8"):
            if is_cjk_or_extended(ch) and 0x4E00 <= ord(ch) <= 0x9FFF:
                buckets["cn"].add(ord(ch))
    ko_file = (I18N_DIR / "ko.ts").resolve()
    if ko_file.exists():
        for ch in ko_file.read_text(encoding="utf-8"):
            if is_cjk_or_extended(ch) and 0x4E00 <= ord(ch) <= 0x9FFF:
                buckets["cn"].add(ord(ch))

    # 5. Any other non-i18n shared source files
    locale_files = {(I18N_DIR / f"{stem}.ts").resolve() for stem, *_ in LOCALE_SPECS}
    skip_files = consumed_files | locale_files | {en_file}

    for path in SCAN_PATHS:
        if not path.exists():
            continue
        files = (
            [path]
            if path.is_file()
            else [
                p for p in path.rglob("*") if p.is_file() and p.suffix in SCAN_SUFFIXES
            ]
        )
        for file_path in files:
            resolved = file_path.resolve()
            if resolved in skip_files:
                continue
            for line in file_path.read_text(encoding="utf-8").splitlines():
                for ch in line:
                    if is_cjk_or_extended(ch):
                        buckets[classify_shared_line(line, ch)].add(ord(ch))

    return {region: sorted(cps) for region, cps in buckets.items()}


def format_unicode_range(codepoints: list[int]) -> str:
    if not codepoints:
        return ""
    ranges: list[str] = []
    start = end = codepoints[0]
    for cp in codepoints[1:]:
        if cp == end + 1:
            end = cp
        else:
            ranges.append(f"U+{start:X}" if start == end else f"U+{start:X}-{end:X}")
            start = end = cp
    ranges.append(f"U+{start:X}" if start == end else f"U+{start:X}-{end:X}")
    return ", ".join(ranges)


# Mirrors scripts/feature/base/locl.py lookup PunctuationTW (applied when config-tc.json sets freeze_feature="cv99").
TC_PUNCTUATION_TW_MAP: dict[str, str] = {
    "uni3001": "uni3001.tw",
    "uni3002": "uni3002.tw",
    "uniFF01": "uniFF01.tw",
    "uniFF0C": "uniFF0C.tw",
    "uniFF1A": "uniFF1A.tw",
    "uniFF1B": "uniFF1B.tw",
    "uniFF1F": "uniFF1F.tw",
}


def read_cjk_freeze_feature(subdir: str) -> str | None:
    cfg_path = CJK_SRC_ROOT / subdir / f"config-{subdir}.json"
    if not cfg_path.exists():
        return None
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    value = data.get("freeze_feature")
    return value if isinstance(value, str) else None


def bake_tc_centered_punctuation(font: TTFont) -> None:
    """Replace base CJK punctuation outlines/metrics/gvar with their .tw centered alternates."""
    glyf = font.get("glyf")
    hmtx = font.get("hmtx")
    gvar = font.get("gvar")
    if glyf is None or hmtx is None:
        return
    for source, target in TC_PUNCTUATION_TW_MAP.items():
        if source in glyf and target in glyf:
            glyf[source] = deepcopy(glyf[target])
            if target in hmtx.metrics:
                hmtx.metrics[source] = hmtx.metrics[target]
            if gvar is not None and target in gvar.variations:
                gvar.variations[source] = deepcopy(gvar.variations[target])


def subset_vf_font(
    src: Path,
    dest: Path,
    codepoints: list[int],
    *,
    freeze_feature: str | None = None,
) -> list[int]:
    font = TTFont(src)
    if freeze_feature == "cv99":
        bake_tc_centered_punctuation(font)
    cmap = font.getBestCmap() or {}
    supported = [cp for cp in codepoints if cp in cmap]
    if not supported:
        return []

    options = subset.Options()
    options.flavor = "woff2"
    options.desubroutinize = False
    options.hinting = False
    options.layout_features = ["calt", "cv95", "cv96", "cv97", "cv98", "cv99"]
    options.name_IDs = ["*"]

    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=supported)
    subsetter.subset(font)
    font.flavor = "woff2"
    font.save(dest)
    return supported


CJK_WIDTH_VARIANTS: tuple[tuple[str, int], ...] = (
    ("NR", 1100),
    ("SL", 1000),
)


def derive_narrowed_cjk_subset(
    src: Path,
    dest: Path,
    target_width: int,
    *,
    base_width: int = 1200,
) -> None:
    """Create a narrower 2:1 CJK subset WOFF2 by centering full-width glyphs."""
    font = TTFont(src)
    glyf = font.get("glyf")
    hmtx = font.get("hmtx")
    if glyf is None or hmtx is None:
        return

    dx = (target_width - base_width) // 2
    shifted_bases: set[str] = set()
    composites: list[str] = []
    for glyph_name in font.getGlyphOrder():
        if glyph_name not in hmtx.metrics:
            continue
        width, _ = hmtx.metrics[glyph_name]
        if width != base_width:
            continue
        glyph = glyf[glyph_name]
        if glyph.isComposite():
            composites.append(glyph_name)
        elif getattr(glyph, "numberOfContours", 0) > 0:
            coords, _, _ = glyph.getCoordinates(glyf)
            coords.translate((dx, 0))
            coords.toInt()
            glyph.coordinates = coords
            glyph.recalcBounds(glyf)
            shifted_bases.add(glyph_name)
        else:
            shifted_bases.add(glyph_name)

    for glyph_name in composites:
        glyph = glyf[glyph_name]
        for component in glyph.components:
            if component.glyphName not in shifted_bases and hasattr(component, "x"):
                component.x = int(component.x) + dx
        glyph.recalcBounds(glyf)

    for glyph_name in font.getGlyphOrder():
        if glyph_name not in hmtx.metrics:
            continue
        width, lsb = hmtx.metrics[glyph_name]
        if width == base_width:
            hmtx.metrics[glyph_name] = (target_width, lsb + dx)

    if "hhea" in font and font["hhea"].advanceWidthMax == base_width:
        font["hhea"].advanceWidthMax = target_width
    if "OS/2" in font:
        font["OS/2"].xAvgCharWidth = target_width // 2
    if "HVAR" in font:
        del font["HVAR"]

    font.flavor = "woff2"
    font.save(dest)


def emit_face_rule(
    family: str,
    out_name: str,
    weight_range: str,
    font_style: str,
    codepoints: list[int],
) -> str:
    unicode_range = format_unicode_range(codepoints)
    return (
        "@font-face {\n"
        f"  font-family: '{family}';\n"
        f"  src: url('./{out_name}') format('woff2');\n"
        f"  font-weight: {weight_range};\n"
        f"  font-style: {font_style};\n"
        "  font-display: swap;\n"
        f"  unicode-range: {unicode_range};\n"
        "}"
    )


def copy_vf_fonts() -> None:
    latin_src = VF_SRC_DIR / "MapleMono[wght]-VF.woff2"
    if latin_src.exists():
        ref_mtime = latin_src.stat().st_mtime
        source_inputs = [
            *REPO_ROOT.glob("sources/*.designspace"),
            *REPO_ROOT.glob("sources/MapleMono-*.ufo/**/*.glif"),
            *REPO_ROOT.glob("sources/features/*.fea"),
        ]
        if any(p.stat().st_mtime > ref_mtime for p in source_inputs):
            _warn(
                "woff2/variable/ appears older than font sources; "
                "run with --latin-source build to rebuild fresh Latin VFs"
            )
    for filename in VF_FILES:
        src = VF_SRC_DIR / filename
        if not src.exists():
            _warn(f"missing VF source: {src}")
            continue
        shutil.copy2(src, OUT_DIR / filename)
        size_kb = (OUT_DIR / filename).stat().st_size / 1024
        _log(f"  VF   {filename} ({size_kb:.1f} KB)")


def build_latin_variable_fonts() -> None:
    """Build default, narrow, and slim Latin variable WOFF2s directly from sources."""
    variable_dir = REPO_ROOT / "fonts" / "Variable"
    with TemporaryDirectory() as tmp:
        stage_dir = Path(tmp)
        for width in RELEASE_VARIABLE_WIDTHS:
            build_args = ["--format", "variable", "--no-nerd-font", "--no-hinted"]
            if width != "default":
                build_args.extend(["--width", width])
            _log(f"  BLD  Latin variable ({width})...")
            build_main(build_args)
            convert_to_web(str(variable_dir), str(stage_dir), flavor="woff2")
        for woff2_path in sorted(stage_dir.glob("*.woff2")):
            target_name = format_woff2_name(woff2_path.name)
            dest = OUT_DIR / target_name
            shutil.copy2(woff2_path, dest)
            size_kb = dest.stat().st_size / 1024
            _log(f"  VF   {target_name} ({size_kb:.1f} KB, built)")


def ensure_cjk_sources() -> None:
    """Resolve missing variable pairs before replacing any website assets."""
    with chdir(REPO_ROOT):
        store = CJKBaseArchiveStore(github_mirror_from_config())
        entries = build_cjk_entries(
            CJKLocaleSelection(cn=True, tc=True, jp=True, kr=True),
            CJKCommonBuildOptions(),
            max_cjk_width=1200,
        )
        for entry in entries:
            if all(path.is_file() for path in variable_paths(entry.build_config)):
                continue
            if not store.ensure_variable_base(entry):
                raise RuntimeError(f"Missing CJK variable base: {entry.locale_name}")


def _file_sig(path: Path) -> list[int | str]:
    st = path.stat()
    return [str(path.relative_to(REPO_ROOT)), st.st_size, st.st_mtime_ns]


def _hash_payload(payload: object) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_build_cache(enabled: bool) -> dict[str, dict[str, object]]:
    if not enabled or not CACHE_PATH.is_file():
        return {}
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return {}
    entries = data.get("entries")
    return entries if isinstance(entries, dict) else {}


def save_build_cache(entries: dict[str, dict[str, object]]) -> None:
    payload = {"version": CACHE_VERSION, "entries": entries}
    CACHE_PATH.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _cached_supported(
    cache: dict[str, dict[str, object]],
    key_name: str,
    digest: str,
    required_files: list[str],
) -> list[int] | None:
    entry = cache.get(key_name)
    if not isinstance(entry, dict) or entry.get("digest") != digest:
        return None
    supported = entry.get("supported")
    if not isinstance(supported, list) or not all(
        isinstance(cp, int) for cp in supported
    ):
        return None
    if not all((OUT_DIR / name).is_file() for name in required_files):
        return None
    return supported


def build_locale_subsets(
    shared_by_region: dict[str, list[int]],
    cache: dict[str, dict[str, object]],
    next_cache: dict[str, dict[str, object]],
    produced: set[str],
) -> None:
    header = (
        "/* Auto-generated by website/scripts/build_fonts.py — do not edit manually. */"
    )

    for i18n_stem, slug, subdir, prefix, _family_suffix in LOCALE_SPECS:
        all_cps, italic_cps = scan_locale_codepoints(i18n_stem)
        shared_set = set(shared_by_region.get(subdir, ()))
        # Reuse glyphs already bundled in the regional shared subset so pages
        # never download duplicate CJK outlines across shared & locale subsets.
        delta_cps = [cp for cp in all_cps if cp not in shared_set]
        normal_src = CJK_SRC_ROOT / subdir / f"MapleMono-{prefix}-VF.ttf"
        italic_src = CJK_SRC_ROOT / subdir / f"MapleMono-{prefix}-Italic-VF.ttf"

        css_rules = [header]

        freeze_feat = read_cjk_freeze_feature(subdir)
        if not normal_src.exists():
            _warn(f"missing CJK VF source: {normal_src}")
        elif delta_cps:
            out_name = f"MapleMono-{prefix}-subset.woff2"
            var_names = [
                f"MapleMono-{prefix}-{tag}-subset.woff2"
                for tag, _w in CJK_WIDTH_VARIANTS
            ]
            cache_key = f"locale:{subdir}:normal"
            digest = _hash_payload(
                {
                    "src": _file_sig(normal_src),
                    "cps": delta_cps,
                    "freeze": freeze_feat,
                    "variants": CJK_WIDTH_VARIANTS,
                }
            )
            cached = _cached_supported(cache, cache_key, digest, [out_name, *var_names])
            if cached is not None:
                supported = cached
                size_kb = (OUT_DIR / out_name).stat().st_size / 1024
                _log(
                    f"  CACH {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, {slug} normal VF)"
                )
            else:
                dest = OUT_DIR / out_name
                supported = subset_vf_font(
                    normal_src, dest, delta_cps, freeze_feature=freeze_feat
                )
                if supported:
                    size_kb = dest.stat().st_size / 1024
                    _log(
                        f"  CJK  {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, {slug} normal VF)"
                    )
                    for variant_tag, target_width in CJK_WIDTH_VARIANTS:
                        var_name = f"MapleMono-{prefix}-{variant_tag}-subset.woff2"
                        derive_narrowed_cjk_subset(
                            dest, OUT_DIR / var_name, target_width
                        )
            next_cache[cache_key] = {"digest": digest, "supported": supported}
            if supported:
                produced.add(out_name)
                produced.update(var_names)
                css_rules.append(
                    emit_face_rule(
                        "Maple Mono CJK Subset",
                        out_name,
                        "100 800",
                        "normal",
                        supported,
                    )
                )
                for variant_tag, _target_width in CJK_WIDTH_VARIANTS:
                    var_name = f"MapleMono-{prefix}-{variant_tag}-subset.woff2"
                    css_rules.append(
                        emit_face_rule(
                            f"Maple Mono CJK Subset {variant_tag}",
                            var_name,
                            "100 800",
                            "normal",
                            supported,
                        )
                    )

        if not italic_src.exists():
            _warn(f"missing CJK Italic VF source: {italic_src}")
        elif italic_cps:
            out_name = f"MapleMono-{prefix}-Italic-subset.woff2"
            var_names = [
                f"MapleMono-{prefix}-{tag}-Italic-subset.woff2"
                for tag, _w in CJK_WIDTH_VARIANTS
            ]
            cache_key = f"locale:{subdir}:italic"
            digest = _hash_payload(
                {
                    "src": _file_sig(italic_src),
                    "cps": italic_cps,
                    "freeze": freeze_feat,
                    "variants": CJK_WIDTH_VARIANTS,
                }
            )
            cached = _cached_supported(cache, cache_key, digest, [out_name, *var_names])
            if cached is not None:
                supported = cached
                size_kb = (OUT_DIR / out_name).stat().st_size / 1024
                _log(
                    f"  CACH {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, {slug} italic VF)"
                )
            else:
                dest = OUT_DIR / out_name
                supported = subset_vf_font(
                    italic_src, dest, italic_cps, freeze_feature=freeze_feat
                )
                if supported:
                    size_kb = dest.stat().st_size / 1024
                    _log(
                        f"  CJK  {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, {slug} italic VF)"
                    )
                    for variant_tag, target_width in CJK_WIDTH_VARIANTS:
                        var_name = (
                            f"MapleMono-{prefix}-{variant_tag}-Italic-subset.woff2"
                        )
                        derive_narrowed_cjk_subset(
                            dest, OUT_DIR / var_name, target_width
                        )
            next_cache[cache_key] = {"digest": digest, "supported": supported}
            if supported:
                produced.add(out_name)
                produced.update(var_names)
                css_rules.append(
                    emit_face_rule(
                        "Maple Mono CJK Subset",
                        out_name,
                        "100 800",
                        "italic",
                        supported,
                    )
                )
                for variant_tag, _target_width in CJK_WIDTH_VARIANTS:
                    var_name = f"MapleMono-{prefix}-{variant_tag}-Italic-subset.woff2"
                    css_rules.append(
                        emit_face_rule(
                            f"Maple Mono CJK Subset {variant_tag}",
                            var_name,
                            "100 800",
                            "italic",
                            supported,
                        )
                    )

        css_name = f"cjk-{slug}.css"
        css_path = OUT_DIR / css_name
        css_path.write_text("\n\n".join(css_rules) + "\n", encoding="utf-8")
        produced.add(css_name)
        _log(f"  CSS  {css_path.relative_to(REPO_ROOT)}")


def build_shared_subsets(
    cache: dict[str, dict[str, object]],
    next_cache: dict[str, dict[str, object]],
    produced: set[str],
) -> dict[str, list[int]]:
    header = (
        "/* Auto-generated by website/scripts/build_fonts.py — do not edit manually. */"
    )
    shared = scan_shared_codepoints()
    css_rules = [header]

    for _i18n_stem, _slug, subdir, prefix, family_suffix in LOCALE_SPECS:
        cps = shared.get(subdir, [])
        if not cps:
            continue
        src = CJK_SRC_ROOT / subdir / f"MapleMono-{prefix}-VF.ttf"
        if not src.exists():
            _warn(f"missing shared CJK VF source: {src}")
            continue
        freeze_feat = read_cjk_freeze_feature(subdir)
        out_name = f"MapleMono-{prefix}-shared-subset.woff2"
        var_names = [
            f"MapleMono-{prefix}-{tag}-shared-subset.woff2"
            for tag, _w in CJK_WIDTH_VARIANTS
        ]
        cache_key = f"shared:{subdir}"
        digest = _hash_payload(
            {
                "src": _file_sig(src),
                "cps": cps,
                "freeze": freeze_feat,
                "variants": CJK_WIDTH_VARIANTS,
            }
        )
        cached = _cached_supported(cache, cache_key, digest, [out_name, *var_names])
        if cached is not None:
            supported = cached
            size_kb = (OUT_DIR / out_name).stat().st_size / 1024
            _log(
                f"  CACH {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, Maple Mono CJK {family_suffix})"
            )
        else:
            dest = OUT_DIR / out_name
            supported = subset_vf_font(src, dest, cps, freeze_feature=freeze_feat)
            if supported:
                size_kb = dest.stat().st_size / 1024
                _log(
                    f"  SHR  {out_name} ({size_kb:.1f} KB, {len(supported)} glyphs, Maple Mono CJK {family_suffix})"
                )
                for variant_tag, target_width in CJK_WIDTH_VARIANTS:
                    var_name = f"MapleMono-{prefix}-{variant_tag}-shared-subset.woff2"
                    derive_narrowed_cjk_subset(dest, OUT_DIR / var_name, target_width)
        next_cache[cache_key] = {"digest": digest, "supported": supported}
        if supported:
            produced.add(out_name)
            produced.update(var_names)
            css_rules.append(
                emit_face_rule(
                    f"Maple Mono CJK {family_suffix}",
                    out_name,
                    "100 800",
                    "normal",
                    supported,
                )
            )
            for variant_tag, _target_width in CJK_WIDTH_VARIANTS:
                var_name = f"MapleMono-{prefix}-{variant_tag}-shared-subset.woff2"
                css_rules.append(
                    emit_face_rule(
                        f"Maple Mono CJK {family_suffix} {variant_tag}",
                        var_name,
                        "100 800",
                        "normal",
                        supported,
                    )
                )

    if CN_CV9X_VF_SRC.exists() and CN_CV9X_LATIN_SRC.exists():
        css_rules.append(
            emit_face_rule(
                "Maple Preview CN CV",
                CN_CV9X_OUT,
                "100 800",
                "normal",
                CN_CV9X_CODEPOINTS,
            )
        )

    css_name = "cjk-shared.css"
    css_path = OUT_DIR / css_name
    css_path.write_text("\n\n".join(css_rules) + "\n", encoding="utf-8")
    produced.add(css_name)
    _log(f"  CSS  {css_path.relative_to(REPO_ROOT)}")
    return shared


def _collect_glyph_with_components(
    glyf: object, glyph_name: str, out: list[str]
) -> None:
    if glyph_name in out or glyph_name not in glyf:  # type: ignore[operator]
        return
    out.append(glyph_name)
    glyph = glyf[glyph_name]  # type: ignore[index]
    if glyph.isComposite():
        for component in glyph.getComponentNames(glyf):
            _collect_glyph_with_components(glyf, component, out)


def build_cn_cv_preview_subset(
    *,
    latin_src: Path = CN_CV9X_LATIN_SRC,
    cache: dict[str, dict[str, object]],
    next_cache: dict[str, dict[str, object]],
    produced: set[str],
) -> None:
    """Build cv95-cv99 variable preview subset from CN-VF and Latin-VF."""
    if not CN_CV9X_VF_SRC.exists() or not latin_src.exists():
        _warn(f"missing source for cv95-cv99 preview: {CN_CV9X_VF_SRC} or {latin_src}")
        return
    dest = OUT_DIR / CN_CV9X_OUT
    fea_raw = generate_fea_string_cn_only()
    cache_key = "cv9x:cn"
    digest = _hash_payload(
        {
            "cn": _file_sig(CN_CV9X_VF_SRC),
            "latin": _file_sig(latin_src),
            "cps": CN_CV9X_CODEPOINTS,
            "fea": hashlib.sha256(fea_raw.encode("utf-8")).hexdigest(),
        }
    )
    if (
        isinstance(cache.get(cache_key), dict)
        and cache[cache_key].get("digest") == digest
        and dest.is_file()
    ):
        next_cache[cache_key] = {"digest": digest}
        produced.add(CN_CV9X_OUT)
        size_kb = dest.stat().st_size / 1024
        _log(
            f"  CACH {CN_CV9X_OUT} ({size_kb:.1f} KB, {len(CN_CV9X_CODEPOINTS)} glyphs, cv95-cv99 VF)"
        )
        return
    cn = TTFont(CN_CV9X_VF_SRC)
    lat = TTFont(latin_src)
    cn_cmap = cn.getBestCmap() or {}
    lat_cmap = lat.getBestCmap() or {}
    cn_order_set = set(cn.getGlyphOrder())

    needed_cn: set[str] = {cn_cmap[cp] for cp in CN_CV9X_CODEPOINTS if cp in cn_cmap}
    needed_cn |= {f"{g}.tw" for g in list(needed_cn) if f"{g}.tw" in cn_order_set}
    needed_cn |= {f"{g}.full" for g in list(needed_cn) if f"{g}.full" in cn_order_set}
    missing_lat = [
        cp for cp in CN_CV9X_CODEPOINTS if cp not in cn_cmap and cp in lat_cmap
    ]
    for cp in missing_lat:
        alt = f"{lat_cmap[cp]}.full"
        if alt in cn_order_set:
            needed_cn.add(alt)

    options = subset.Options()
    options.hinting = False
    options.desubroutinize = False
    options.layout_features = []
    options.name_IDs = ["*"]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(glyphs=needed_cn)
    subsetter.subset(cn)

    cn_order = cn.getGlyphOrder()
    cn_glyf = cn["glyf"]
    cn_hmtx = cn["hmtx"].metrics
    lat_glyf = lat["glyf"]
    lat_hmtx = lat["hmtx"].metrics
    cn_gvar = cn.get("gvar")
    lat_gvar = lat.get("gvar")

    for cp in missing_lat:
        base_name = lat_cmap[cp]
        to_copy: list[str] = []
        _collect_glyph_with_components(lat_glyf, base_name, to_copy)
        for gname in to_copy:
            if gname not in cn_glyf:
                cn_order.append(gname)
                cn_glyf[gname] = deepcopy(lat_glyf[gname])
                cn_hmtx[gname] = lat_hmtx[gname]
                if (
                    cn_gvar is not None
                    and lat_gvar is not None
                    and gname in lat_gvar.variations
                ):
                    cn_gvar.variations[gname] = deepcopy(lat_gvar.variations[gname])
        for subtable in cn["cmap"].tables:
            if subtable.isUnicode():
                subtable.cmap[cp] = base_name

    cn.setGlyphOrder(cn_order)
    if "maxp" in cn:
        cn["maxp"].numGlyphs = len(cn_order)

    fea_source = CNFeatureFilter(set(cn_order))(fea_raw)
    addOpenTypeFeaturesFromString(cn, fea_source)
    cn.flavor = "woff2"
    cn.save(dest)
    cn.close()
    lat.close()
    next_cache[cache_key] = {"digest": digest}
    produced.add(CN_CV9X_OUT)
    size_kb = dest.stat().st_size / 1024
    _log(
        f"  CV   {CN_CV9X_OUT} ({size_kb:.1f} KB, {len(CN_CV9X_CODEPOINTS)} glyphs, cv95-cv99 VF)"
    )


def build_nf_preview_subsets(
    cache: dict[str, dict[str, object]],
    next_cache: dict[str, dict[str, object]],
    produced: set[str],
) -> None:
    """Subset real Nerd Font preview and terminal glyphs from sources/MapleMono-NF-Base*.ttf."""
    for src_name, out_name, codepoints in NF_PREVIEW_SPECS:
        src = NF_SRC_DIR / src_name
        if not src.exists():
            _warn(f"missing NF Base source: {src}")
            continue
        dest = OUT_DIR / out_name
        cache_key = f"nf:{out_name}"
        digest = _hash_payload({"src": _file_sig(src), "cps": list(codepoints)})
        if (
            isinstance(cache.get(cache_key), dict)
            and cache[cache_key].get("digest") == digest
            and dest.is_file()
        ):
            next_cache[cache_key] = {"digest": digest}
            produced.add(out_name)
            size_kb = dest.stat().st_size / 1024
            _log(f"  CACH {out_name} ({size_kb:.1f} KB, {len(codepoints)} glyphs)")
            continue
        font = TTFont(src)
        options = subset.Options()
        options.flavor = "woff2"
        options.hinting = False
        options.desubroutinize = True
        options.layout_features = []
        options.name_IDs = ["*"]
        options.notdef_outline = True
        subsetter = subset.Subsetter(options=options)
        subsetter.populate(unicodes=codepoints)
        subsetter.subset(font)
        font.save(dest)
        next_cache[cache_key] = {"digest": digest}
        produced.add(out_name)
        size_kb = dest.stat().st_size / 1024
        _log(f"  NF   {out_name} ({size_kb:.1f} KB, {len(codepoints)} glyphs)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build website font assets.")
    parser.add_argument(
        "--latin-source",
        choices=("copy", "build", "keep"),
        default="build",
        help=(
            "How to provide Latin variable WOFF2 fonts: "
            "'build' fresh from sources/ (default), "
            "'copy' from woff2/variable/, or "
            "'keep' existing files in website/public/fonts/."
        ),
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Ignore website/public/fonts/.build-cache.json and rebuild all subsets.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ensure_cjk_sources()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache = load_build_cache(enabled=not args.no_cache)
    next_cache: dict[str, dict[str, object]] = {}
    produced: set[str] = set()

    _log("Building website font assets (locale-aware CJK variable subsets)...")
    if args.latin_source == "build":
        build_latin_variable_fonts()
    elif args.latin_source == "copy":
        copy_vf_fonts()
    else:
        missing = [name for name in VF_FILES if not (OUT_DIR / name).is_file()]
        if missing:
            raise FileNotFoundError(
                f"--latin-source keep requested, but missing files: {', '.join(missing)}"
            )
        _log(f"  VF   keeping {len(VF_FILES)} existing Latin variable WOFF2 files")

    latin_src = (
        OUT_DIR / "MapleMono[wght]-VF.woff2"
        if args.latin_source in ("build", "keep")
        else CN_CV9X_LATIN_SRC
    )
    build_nf_preview_subsets(cache, next_cache, produced)
    build_cn_cv_preview_subset(
        latin_src=latin_src, cache=cache, next_cache=next_cache, produced=produced
    )
    shared = build_shared_subsets(cache, next_cache, produced)
    build_locale_subsets(shared, cache, next_cache, produced)

    for pattern in (
        "MapleMono-*-subset.woff2",
        "MapleMono-NF*-preview.woff2",
        CN_CV9X_OUT,
        "cjk*.css",
    ):
        for old_file in OUT_DIR.glob(pattern):
            if old_file.name not in produced:
                old_file.unlink()
    save_build_cache(next_cache)


if __name__ == "__main__":
    main()
