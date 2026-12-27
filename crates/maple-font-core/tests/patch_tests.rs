use std::collections::BTreeMap;
use std::path::PathBuf;

use fontoxide_pens::recording_pen::RecordingPen;
use fontoxide_ttlib::tables::{Cff, Cff2, Cmap, Hhea, Hmtx, Os2};
use fontoxide_ttlib::{Font, GlyphSet, ReadOptions};
use maple_font_core::patch::metrics::calculate_line_height_metrics;
use maple_font_core::patch::names::parse_style_name;
use maple_font_core::patch::weights::{compose_wght_avar_segments, resolve_weight_mapping};
use maple_font_core::{
    FreezeStatus, OutlineFormat, PatchConfig, VerticalMetrics, inspect_font, patch_font,
};

fn nf_base_font_bytes() -> Vec<u8> {
    let path =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../sources/MapleMono-NF-Base.ttf");
    std::fs::read(&path).expect("read sources/MapleMono-NF-Base.ttf")
}

#[test]
fn line_height_formula_matches_python() {
    assert_eq!(
        calculate_line_height_metrics(1.0, (1020.0, -300.0)),
        (1020, -300)
    );
    assert_eq!(
        calculate_line_height_metrics(1.25, (1020.0, -300.0)),
        (1275, -375)
    );
}

#[test]
fn parse_style_name_matches_python() {
    let regular = parse_style_name("Regular");
    assert!(regular.is_skip_subfamily);
    assert_eq!(regular.family_suffix, "");
    assert_eq!(regular.legacy_style, "Regular");

    let semibold_italic = parse_style_name("SemiBoldItalic");
    assert!(!semibold_italic.is_skip_subfamily);
    assert_eq!(semibold_italic.family_suffix, " SemiBold");
    assert_eq!(semibold_italic.legacy_style, "Italic");
    assert_eq!(semibold_italic.preferred_style, "SemiBold Italic");
    assert!(semibold_italic.is_italic);
}

#[test]
fn freeze_config_str_orders_tags_and_ignores_default_calt() {
    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("calt".into(), FreezeStatus::Disable);
    cfg.feature_freeze
        .insert("ss01".into(), FreezeStatus::Enable);
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Ignore);
    assert_eq!(cfg.freeze_config_str(), "-calt;+ss01;");
}

#[test]
fn codepoint_alias_validation_rejects_self_mapping() {
    let mut cfg = PatchConfig::default();
    cfg.codepoint_alias.insert("0x2010".into(), "0x2010".into());
    assert!(cfg.parsed_codepoint_aliases().is_err());
}

#[test]
fn inspect_and_patch_real_ttf_is_deterministic() {
    let bytes = nf_base_font_bytes();
    let info = inspect_font(&bytes).expect("inspect nf base");
    assert_eq!(info.outline_format, OutlineFormat::Glyf);
    assert!(!info.is_variable);
    assert!(info.glyph_count > 100);
    let base_metrics = info.vertical_metrics.clone().expect("hhea metrics");

    let mut cfg = PatchConfig {
        family_name: Some("Maple Custom Very Long Family Name For Test".into()),
        font_version: Some("8.123".into()),
        line_height: 1.2,
        base_vertical_metrics: Some(VerticalMetrics {
            ascender: base_metrics.ascender,
            descender: base_metrics.descender,
        }),
        timestamp: Some(1_700_000_000.0),
        ..PatchConfig::default()
    };
    cfg.codepoint_alias.insert("0x2010".into(), "0x002D".into());

    let res1 = patch_font(&bytes, &cfg).expect("patch 1");
    let res2 = patch_font(&bytes, &cfg).expect("patch 2");
    assert_eq!(
        res1.bytes, res2.bytes,
        "patched output must be deterministic"
    );
    assert!(
        res1.warnings.iter().any(|w| w.contains("31 characters")),
        "expected >31 char warning, got {:?}",
        res1.warnings
    );

    let patched_info = inspect_font(&res1.bytes).expect("inspect patched");
    assert_eq!(
        patched_info.names.family_name.as_deref(),
        Some("Maple Custom Very Long Family Name For Test")
    );
    assert_eq!(patched_info.names.version.as_deref(), Some("8.123"));

    let (expected_asc, expected_desc) = calculate_line_height_metrics(
        1.2,
        (base_metrics.ascender as f64, base_metrics.descender as f64),
    );
    let mut font = Font::read(res1.bytes, ReadOptions::default()).expect("read patched font");
    let hhea = font.get::<Hhea>().expect("hhea").expect("has hhea");
    assert_eq!(hhea.ascent, expected_asc);
    assert_eq!(hhea.descent, expected_desc);

    let os2 = font.get::<Os2>().expect("os2").expect("has os2");
    assert_eq!(os2.s_typo_ascender, expected_asc);
    assert_eq!(os2.s_typo_descender, expected_desc);
    assert_eq!(os2.us_win_ascent, expected_asc.max(0) as u16);
    assert_eq!(os2.us_win_descent, (-expected_desc).max(0) as u16);

    let best_cmap: BTreeMap<u32, u32> = font
        .get::<Cmap>()
        .expect("cmap")
        .expect("has cmap")
        .get_best_cmap(&[(3, 10), (3, 1)])
        .cloned()
        .expect("best cmap");
    assert_eq!(best_cmap.get(&0x2010), best_cmap.get(&0x002D));
}

#[test]
fn weight_mapping_validation_enforces_endpoints_and_order() {
    let mut bad_thin = BTreeMap::new();
    bad_thin.insert("thin".into(), 150);
    assert!(resolve_weight_mapping(&bad_thin).is_err());

    let mut bad_max = BTreeMap::new();
    bad_max.insert("extrabold".into(), 900);
    assert!(resolve_weight_mapping(&bad_max).is_err());

    let mut non_monotonic = BTreeMap::new();
    non_monotonic.insert("medium".into(), 400);
    assert!(resolve_weight_mapping(&non_monotonic).is_err());

    let mut unknown = BTreeMap::new();
    unknown.insert("black".into(), 900);
    assert!(resolve_weight_mapping(&unknown).is_err());

    let mut valid = BTreeMap::new();
    valid.insert("regular".into(), 350);
    valid.insert("bold".into(), 650);
    let resolved = resolve_weight_mapping(&valid).expect("valid weight_mapping");
    assert_eq!(resolved["regular"], 350);
    assert_eq!(resolved["bold"], 650);
    assert_eq!(resolved["thin"], 100);
    assert_eq!(resolved["extrabold"], 800);
}

#[test]
fn compose_wght_avar_segments_preserves_design_endpoints_and_default() {
    let mut overrides = BTreeMap::new();
    overrides.insert("regular".into(), 350);
    overrides.insert("bold".into(), 650);
    let mapping = resolve_weight_mapping(&overrides).expect("valid weight_mapping");

    let segs = compose_wght_avar_segments(100.0, 400.0, 800.0, &[], &mapping);
    assert_eq!(segs.first(), Some(&(-1.0, -1.0)));
    assert_eq!(segs.last(), Some(&(1.0, 1.0)));
    assert!(
        segs.contains(&(0.0, 0.0)),
        "default must map 0 -> 0: {segs:?}"
    );

    let bold_entry = segs
        .iter()
        .find(|(from, _)| (*from - (300.0 / 450.0)).abs() < 0.001)
        .expect("bold segment");
    assert!(
        (bold_entry.1 - 0.75).abs() < 0.001,
        "bold user 650 should map to design norm 0.75 (700), got {:?}",
        bold_entry
    );
}

#[test]
fn patch_static_font_applies_custom_weight_mapping() {
    let bytes = nf_base_font_bytes();
    let mut cfg = PatchConfig::default();
    cfg.weight_mapping.insert("regular".into(), 350);
    cfg.weight_mapping.insert("bold".into(), 650);

    let res = patch_font(&bytes, &cfg).expect("patch weight_mapping");
    let info = inspect_font(&res.bytes).expect("inspect patched");
    assert_eq!(info.weight_class, Some(350));
}

#[cfg(feature = "woff")]
#[test]
fn patch_woff2_variable_font_preserves_woff2_flavor() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .join("woff2/variable/MapleMono[wght]-VF.woff2");
    let bytes = std::fs::read(&path).expect("read woff2 fixture");
    assert_eq!(&bytes[..4], b"wOF2");

    let mut cfg = PatchConfig::default();
    cfg.family_name = Some("Maple Mono Custom".into());
    cfg.line_height = 1.1;
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);

    let res = patch_font(&bytes, &cfg).expect("patch woff2");
    assert_eq!(&res.bytes[..4], b"wOF2", "patched output must stay WOFF2");

    let info = inspect_font(&res.bytes).expect("inspect patched woff2");
    assert!(info.is_variable);
    assert_eq!(info.names.family_name.as_deref(), Some("Maple Mono Custom"));
}

fn fixture_bytes(name: &str) -> Vec<u8> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests/fixtures")
        .join(name);
    std::fs::read(&path).unwrap_or_else(|e| panic!("read fixture {name}: {e}"))
}

fn record_glyph_ops(
    font: &mut Font,
    glyph_name: &str,
) -> Vec<fontoxide_pens::recording_pen::PenOp> {
    let glyph_set = GlyphSet::new(font).expect("glyph set");
    let mut pen = RecordingPen::new();
    glyph_set.draw(glyph_name, &mut pen).expect("draw glyph");
    pen.value
}

#[test]
fn freeze_cff_otf_copies_outline_and_hmtx() {
    let bytes = fixture_bytes("cff_simple.otf");
    let mut orig = Font::read(bytes.clone(), ReadOptions::default()).expect("read orig CFF");
    let expected_ops = record_glyph_ops(&mut orig, "zero.zero");
    let expected_hmtx = orig
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(2)
        .expect("zero.zero metric");

    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    let res = patch_font(&bytes, &cfg).expect("patch CFF");
    assert!(res.warnings.is_empty(), "warnings: {:?}", res.warnings);

    let mut patched = Font::read(res.bytes, ReadOptions::default()).expect("read patched CFF");
    assert!(patched.has::<Cff>());
    assert_eq!(record_glyph_ops(&mut patched, "zero"), expected_ops);
    let got_hmtx = patched
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(1)
        .expect("zero metric");
    assert_eq!(got_hmtx, expected_hmtx);
}

#[test]
fn freeze_cff2_otf_copies_outline_and_hmtx() {
    let bytes = fixture_bytes("cff2_simple.otf");
    let mut orig = Font::read(bytes.clone(), ReadOptions::default()).expect("read orig CFF2");
    let order = orig.glyph_order().expect("order");
    let g1 = order.name(1);
    let g2 = order.name(2);
    let expected_ops = record_glyph_ops(&mut orig, &g2);
    let expected_hmtx = orig
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(2)
        .expect("target metric");

    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    let res = patch_font(&bytes, &cfg).expect("patch CFF2");
    assert!(res.warnings.is_empty(), "warnings: {:?}", res.warnings);

    let mut patched = Font::read(res.bytes, ReadOptions::default()).expect("read patched CFF2");
    assert!(patched.has::<Cff2>());
    assert_eq!(record_glyph_ops(&mut patched, &g1), expected_ops);
    let got_hmtx = patched
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(1)
        .expect("source metric");
    assert_eq!(got_hmtx, expected_hmtx);
}

#[test]
fn freeze_cid_keyed_cff_updates_top_dict_fd_select_and_local_subrs() {
    let bytes = fixture_bytes("cff_cid.otf");
    let mut orig = Font::read(bytes.clone(), ReadOptions::default()).expect("read orig CID CFF");
    let expected_ops = record_glyph_ops(&mut orig, "cid00002");
    let expected_hmtx = orig
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(2)
        .expect("cid00002 metric");

    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    let res = patch_font(&bytes, &cfg).expect("patch CID CFF");
    assert!(res.warnings.is_empty(), "warnings: {:?}", res.warnings);

    let mut patched = Font::read(res.bytes, ReadOptions::default()).expect("read patched CID CFF");
    let cff = patched.get::<Cff>().expect("CFF").expect("has CFF");
    let top_dict = &cff.cff.top_dicts[0];
    let top_fd = top_dict
        .fd_select
        .as_ref()
        .expect("TopDict FDSelect")
        .gid_array
        .clone();
    assert_eq!(top_fd, vec![Some(0), Some(1), Some(1)]);
    let cs_fd = top_dict
        .char_strings
        .as_ref()
        .and_then(|cs| cs.fd_select.clone())
        .expect("CharStrings FDSelect");
    assert_eq!(cs_fd, vec![Some(0), Some(1), Some(1)]);

    assert_eq!(record_glyph_ops(&mut patched, "cid00001"), expected_ops);
    let got_hmtx = patched
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .get(1)
        .expect("cid00001 metric");
    assert_eq!(got_hmtx, expected_hmtx);
}
