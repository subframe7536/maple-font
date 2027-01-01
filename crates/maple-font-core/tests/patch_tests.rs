use std::collections::BTreeMap;
use std::path::PathBuf;

use fontoxide_pens::recording_pen::RecordingPen;
use fontoxide_ttlib::ot::types::{
    AxisRecord, AxisRecordArray, AxisValue, AxisValueArray, AxisValueFormat2, LookupSubTable,
};
use fontoxide_ttlib::tables::{
    Avar, Cff, Cff2, Cmap, Fvar, Gsub, Head, Hhea, Hmtx, Name, Os2, Stat,
};
use fontoxide_ttlib::{Font, GlyphSet, ReadOptions, Tag};
#[cfg(all(feature = "woff", feature = "cjk"))]
use maple_font_core::cjk::{InstanceSpec, instantiate_variable_font};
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
        calculate_line_height_metrics(1.25, (802., -222.)),
        (1002, -278)
    );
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

#[test]
fn explicit_timestamp_and_non_bmp_coverage_survive_serialization() {
    let bytes = fixture_bytes("cff_simple.otf");
    for ts in [1_700_000_000, 1_800_000_000] {
        let cfg = PatchConfig {
            timestamp: Some(ts as f64),
            codepoint_alias: BTreeMap::from([("0x10000".into(), "0x0030".into())]),
            ..Default::default()
        };
        let mut f =
            Font::read(patch_font(&bytes, &cfg).unwrap().bytes, Default::default()).unwrap();
        assert_eq!(f.require::<Head>().unwrap().modified, ts + 2_082_844_800u64);
        assert_eq!(f.require::<Os2>().unwrap().us_last_char_index, 0xffff);
    }
}

#[test]
fn missing_calt_bakes_single_substitution_and_preserves_requested_id() {
    let mut f = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
    f.require::<Name>()
        .unwrap()
        .set_name("Original;".to_string(), 3, 3, 1, 0x409);
    let cfg = PatchConfig {
        family_name: Some("Custom".into()),
        append_freeze_suffix_only: true,
        moving_rules: vec!["zero".into()],
        feature_freeze: BTreeMap::from([("zero".into(), FreezeStatus::Enable)]),
        ..Default::default()
    };
    let result = patch_font(&f.write(&Default::default()).unwrap(), &cfg).unwrap();
    assert_eq!(
        inspect_font(&result.bytes)
            .unwrap()
            .names
            .unique_id
            .as_deref(),
        Some("Original;+zero;")
    );
    let mut out = Font::read(result.bytes, Default::default()).unwrap();
    assert_eq!(out.require::<Hmtx>().unwrap().get(1), Some((700, 50)));
}

#[test]
fn simultaneous_cff_substitutions_swap_outlines_and_advances() {
    let mut f = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
    let a = record_glyph_ops(&mut f, "zero");
    let b = record_glyph_ops(&mut f, "zero.zero");
    let list = f
        .require::<Gsub>()
        .unwrap()
        .table
        .lookup_list
        .as_mut()
        .unwrap();
    for lookup in list.lookup.iter_mut().flatten() {
        for sub in lookup.sub_table.iter_mut().flatten() {
            if let LookupSubTable::SingleSubst(single) = sub.as_mut() {
                single.mapping.insert(2, 1);
            }
        }
    }
    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    maple_font_core::patch::feature::freeze_features(&mut f, &cfg, &mut vec![]).unwrap();
    assert_eq!(record_glyph_ops(&mut f, "zero"), b);
    assert_eq!(record_glyph_ops(&mut f, "zero.zero"), a);
    let metrics = f.require::<Hmtx>().unwrap();
    assert_eq!(
        (metrics.get(1), metrics.get(2)),
        (Some((700, 50)), Some((600, 50)))
    );
}

#[test]
fn shared_chained_substitutions_are_not_baked() {
    let mut font = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
    let before = record_glyph_ops(&mut font, "zero");
    let gsub = &mut font.require::<Gsub>().unwrap().table;
    let records = &mut gsub.feature_list.as_mut().unwrap().feature_record;
    let mut shared = records
        .iter()
        .find(|r| r.feature_tag == Tag::new(b"zero"))
        .unwrap()
        .clone();
    shared.feature_tag = Tag::new(b"ss01");
    records.push(shared);
    for lookup in gsub
        .lookup_list
        .as_mut()
        .unwrap()
        .lookup
        .iter_mut()
        .flatten()
    {
        for sub in lookup.sub_table.iter_mut().flatten() {
            if let LookupSubTable::SingleSubst(single) = sub.as_mut() {
                single.mapping.insert(2, 0);
            }
        }
    }
    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    let mut warnings = Vec::new();
    maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut warnings).unwrap();
    assert!(warnings.iter().any(|w| w.contains("shared GSUB")));
    assert_eq!(record_glyph_ops(&mut font, "zero"), before);
}

#[test]
fn freezing_preserves_shared_lookups_and_does_not_duplicate_moved_rules() {
    let mut font = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
    let records = &mut font
        .require::<Gsub>()
        .unwrap()
        .table
        .feature_list
        .as_mut()
        .unwrap()
        .feature_record;
    let mut shared = records
        .iter()
        .find(|r| r.feature_tag == Tag::new(b"zero"))
        .unwrap()
        .clone();
    let original = shared.feature.as_ref().unwrap().lookup_list_index.clone();
    assert!(!original.is_empty());
    shared.feature_tag = Tag::new(b"ss01");
    let mut calt = shared.clone();
    calt.feature_tag = Tag::new(b"calt");
    calt.feature.as_mut().unwrap().lookup_list_index.clear();
    records.extend([shared, calt]);
    let mut cfg = PatchConfig {
        feature_freeze: BTreeMap::from([("zero".into(), FreezeStatus::Enable)]),
        moving_rules: vec!["zero".into()],
        ..Default::default()
    };
    for _ in 0..2 {
        maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut vec![]).unwrap();
    }
    cfg.moving_rules.clear();
    maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut vec![]).unwrap();
    let records = &font
        .require::<Gsub>()
        .unwrap()
        .table
        .feature_list
        .as_ref()
        .unwrap()
        .feature_record;
    for rec in records {
        let indices = &rec.feature.as_ref().unwrap().lookup_list_index;
        if rec.feature_tag == Tag::new(b"zero") {
            assert!(indices.is_empty());
        } else if [Tag::new(b"ss01"), Tag::new(b"calt")].contains(&rec.feature_tag) {
            assert_eq!(indices, &original);
        }
    }
}

#[test]
fn weight_mapping_retains_breakpoints_and_is_repeatable() {
    let mapping = resolve_weight_mapping(&BTreeMap::new()).unwrap();
    let extra = [(-1., -1.), (0., 0.), (0.125, 0.1875), (1., 1.)];
    assert!(compose_wght_avar_segments(100., 400., 800., &extra, &mapping).contains(&extra[2]));
    let mut bytes =
        include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf").to_vec();
    let mut cfg = PatchConfig::default();
    cfg.weight_mapping.insert("regular".into(), 350);
    let mut maps = Vec::new();
    for _ in 0..2 {
        bytes = patch_font(&bytes, &cfg).unwrap().bytes;
        let mut font = Font::read(bytes.clone(), Default::default()).unwrap();
        maps.push(font.require::<Avar>().unwrap().segments.clone());
    }
    assert_eq!(maps[0], maps[1]);
}

#[cfg(feature = "woff")]
#[test]
fn mixed_fraction_lookups_remain_intact() {
    let bytes = include_bytes!("../../../woff2/variable/MapleMono[wght]-VF.woff2");
    let mut font = Font::read(bytes.as_slice(), Default::default()).unwrap();
    let cfg = PatchConfig {
        feature_freeze: BTreeMap::from([("frac".into(), FreezeStatus::Enable)]),
        moving_rules: vec![],
        ..Default::default()
    };
    let mut warnings = Vec::new();
    font.require::<Gsub>().unwrap();
    let before = font.table_data(Tag::new(b"GSUB")).unwrap();
    maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut warnings).unwrap();
    assert!(
        warnings
            .iter()
            .any(|w| w.contains("frac") && w.contains("contextual"))
    );
    assert_eq!(before, font.table_data(Tag::new(b"GSUB")).unwrap());
}

#[cfg(all(feature = "woff", feature = "cjk"))]
#[test]
fn cv10_freeze_commutes_with_instantiation() {
    let bytes = include_bytes!("../../../woff2/variable/MapleMono[wght]-VF.woff2");
    let mut source = Font::read(bytes.to_vec(), Default::default()).unwrap();
    source.flavor = None;
    source.flavor_data = None;
    let bytes = source.write(&Default::default()).unwrap();
    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("cv10".into(), FreezeStatus::Enable);
    let frozen = patch_font(&bytes, &cfg).unwrap().bytes;
    let order = source.glyph_order().unwrap();
    let mut baked = Font::read(&frozen[..], Default::default()).unwrap();
    let map = baked
        .require::<fontoxide_ttlib::tables::Hvar>()
        .unwrap()
        .adv_width_map
        .as_ref()
        .unwrap();
    assert_eq!(
        map.mapping[&order.id("Z").unwrap()],
        u64::from(order.id("Z.cv10").unwrap())
    );
    assert_eq!(map.mapping.len(), baked.glyph_count().unwrap() as usize);
    let twice = patch_font(&frozen, &cfg).unwrap().bytes;
    assert_eq!(
        inspect_font(&frozen).unwrap().glyph_count,
        inspect_font(&twice).unwrap().glyph_count
    );
    let mut font = Font::read(&twice[..], Default::default()).unwrap();
    for feature in &font
        .require::<Gsub>()
        .unwrap()
        .table
        .feature_list
        .as_ref()
        .unwrap()
        .feature_record
    {
        if feature.feature_tag == Tag::new(b"cv10") {
            assert!(
                feature
                    .feature
                    .as_ref()
                    .unwrap()
                    .lookup_list_index
                    .is_empty()
            );
        }
    }
    for w in [100., 400., 800.] {
        let spec = InstanceSpec {
            axes: BTreeMap::from([("wght".into(), w)]),
            ..Default::default()
        };
        let mut actual = Font::read(
            instantiate_variable_font(&twice, &spec).unwrap(),
            Default::default(),
        )
        .unwrap();
        let mut reference = Font::read(
            instantiate_variable_font(&bytes, &spec).unwrap(),
            Default::default(),
        )
        .unwrap();
        for name in ["Z", "z", "Zeta"] {
            let gid = actual.glyph_id(name).unwrap();
            let alt = if name == "Zeta" {
                gid
            } else {
                reference.glyph_id(&format!("{name}.cv10")).unwrap()
            };
            let order = actual.glyph_order().unwrap();
            let orig = reference.glyph_order().unwrap();
            let expected = reference
                .require::<fontoxide_ttlib::tables::Glyf>()
                .unwrap()
                .coordinates(alt, &orig, false)
                .unwrap();
            let got = actual
                .require::<fontoxide_ttlib::tables::Glyf>()
                .unwrap()
                .coordinates(gid, &order, false)
                .unwrap();
            assert_eq!(got.0, expected.0, "{name} at {w}");
            assert_eq!(got.1, expected.1);
            let original_alt = actual
                .require::<fontoxide_ttlib::tables::Glyf>()
                .unwrap()
                .coordinates(alt, &order, false)
                .unwrap();
            assert_eq!(
                original_alt.0, expected.0,
                "original alternate {name} at {w}"
            );
            assert_eq!(original_alt.1, expected.1);
        }
    }
}

#[test]
fn stat_range_tracks_remapped_regular_weight() {
    let mut font = Font::read(
        include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf").as_slice(),
        ReadOptions::default(),
    )
    .unwrap();
    let mut stat = Stat::default();
    stat.design_axis_record = Some(Box::new(AxisRecordArray {
        axis: vec![AxisRecord {
            axis_tag: Tag::new(b"wght"),
            ..Default::default()
        }],
    }));
    stat.axis_value_array = Some(Box::new(AxisValueArray {
        axis_value: vec![Some(Box::new(AxisValue::Format2(AxisValueFormat2 {
            nominal_value: 400.,
            range_min_value: 350.,
            range_max_value: 449.,
            ..Default::default()
        })))],
    }));
    font.insert(Box::new(stat));
    let mut cfg = PatchConfig::default();
    cfg.weight_mapping.insert("regular".into(), 320);
    maple_font_core::patch::weights::apply_weight_mapping(&mut font, &cfg).unwrap();
    let values = font
        .require::<Stat>()
        .unwrap()
        .axis_value_array
        .as_ref()
        .unwrap();
    let Some(AxisValue::Format2(v)) = values.axis_value[0].as_deref() else {
        panic!("missing STAT range")
    };
    assert_eq!(v.nominal_value, 320.);
    assert_eq!(v.range_min_value, 310.);
    assert!((v.range_max_value - 408.2).abs() < 1e-6);
}

#[test]
fn remap_without_named_instances_uses_stat_or_reports_ambiguity() {
    let bytes = include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut font = Font::read(bytes.as_slice(), ReadOptions::default()).unwrap();
    font.require::<Fvar>().unwrap().instances.clear();
    let mut cfg = PatchConfig::default();
    cfg.weight_mapping.insert("bold".into(), 650);
    let mut patched = font.write(&Default::default()).unwrap();
    let mut maps = Vec::new();
    for _ in 0..2 {
        patched = patch_font(&patched, &cfg).unwrap().bytes;
        let mut out = Font::read(patched.as_slice(), ReadOptions::default()).unwrap();
        maps.push(out.require::<Avar>().unwrap().segments.clone());
    }
    assert_eq!(maps[0], maps[1]);
    let wght = Tag::new(b"wght");
    assert!(maps[0][&wght].iter().any(|&(from, _)| from == 0.625));
    font.remove(Tag::new(b"STAT"));
    font.remove(Tag::new(b"avar"));
    let ambiguous = font.write(&Default::default()).unwrap();
    let err = patch_font(&ambiguous, &cfg).unwrap_err();
    assert!(err.to_string().contains("cannot remap bold"), "{err}");
}

#[cfg(feature = "woff")]
#[test]
fn freeze_expands_short_explicit_hvar_map() {
    let bytes = include_bytes!("../../../woff2/variable/MapleMono[wght]-VF.woff2");
    let mut font = Font::read(bytes.as_slice(), ReadOptions::default()).unwrap();
    let order = font.glyph_order().unwrap();
    let z_gid = order.id("Z").unwrap();
    let last_gid = order.len() as u32 - 1;
    let count = order.len() as u32;
    font.require::<fontoxide_ttlib::tables::Hvar>()
        .unwrap()
        .adv_width_map = Some(Box::new(fontoxide_ttlib::ot::varmap::VarIdxMap {
        mapping: (0..count).map(|gid| (gid, 7)).collect(),
    }));
    let encoded = font.write(&Default::default()).unwrap();
    // Confirm the serialized HVAR actually stores a short 1-entry DeltaSetIndexMap.
    let mut check = Font::read(encoded.as_slice(), Default::default()).unwrap();
    let raw_hvar = check.table_data(Tag::new(b"HVAR")).unwrap();
    let adv_map_off = u32::from_be_bytes(raw_hvar[8..12].try_into().unwrap()) as usize;
    let map_count = u16::from_be_bytes(
        raw_hvar[adv_map_off + 2..adv_map_off + 4]
            .try_into()
            .unwrap(),
    );
    assert_eq!(map_count, 1);

    let mut cfg = PatchConfig::default();
    cfg.feature_freeze
        .insert("cv10".into(), FreezeStatus::Enable);
    let frozen = patch_font(&encoded, &cfg).unwrap().bytes;
    let mut out = Font::read(frozen, Default::default()).unwrap();
    let mapping = &out
        .require::<fontoxide_ttlib::tables::Hvar>()
        .unwrap()
        .adv_width_map
        .as_ref()
        .unwrap()
        .mapping;
    assert_eq!(mapping[&z_gid], 7);
    assert_eq!(mapping[&last_gid], 7);
}

#[cfg(feature = "woff")]
#[test]
fn standard_zero_isolates_composite_cycles_and_calt_skips_baked_lookups() {
    let mut font = Font::read(
        include_bytes!("../../../woff2/variable/MapleMono[wght]-VF.woff2").as_slice(),
        ReadOptions::default(),
    )
    .unwrap();
    let zero_gid = font.glyph_id("zero").unwrap();
    let alt_gid = font.glyph_id("zero.zero").unwrap();
    // Make `zero.zero` reference `zero` so an unisolated swap would create a cycle.
    font.get::<fontoxide_ttlib::tables::Gvar>().unwrap();
    let comp = fontoxide_ttlib::tables::glyf::Glyph {
        number_of_contours: -1,
        components: vec![fontoxide_ttlib::tables::glyf::GlyphComponent {
            glyph: zero_gid,
            flags: 0x0002,
            placement: fontoxide_ttlib::tables::glyf::ComponentPlacement::Offset {
                x: fontoxide_ttlib::tables::glyf::Number::Int(0),
                y: fontoxide_ttlib::tables::glyf::Number::Int(0),
            },
            transform: None,
        }],
        program: Some(Default::default()),
        ..Default::default()
    };
    font.require::<fontoxide_ttlib::tables::Glyf>()
        .unwrap()
        .glyphs
        .insert(alt_gid, comp);
    font.require::<fontoxide_ttlib::tables::Gvar>()
        .unwrap()
        .set(alt_gid, Vec::new());
    let patched = patch_font(
        &font.write(&Default::default()).unwrap(),
        &PatchConfig {
            standard_zero: true,
            ..Default::default()
        },
    )
    .unwrap();
    let mut out = Font::read(patched.bytes, Default::default()).unwrap();
    let zero_comp = out
        .require::<fontoxide_ttlib::tables::Glyf>()
        .unwrap()
        .glyphs[&zero_gid]
        .components[0]
        .glyph;
    assert_ne!(zero_comp, zero_gid);
    assert_ne!(zero_comp, alt_gid);

    // Ensure a single-subst lookup shared between a moving rule and a baked rule is not left in calt.
    let mut shared = Font::read(
        include_bytes!("../../../woff2/variable/MapleMono[wght]-VF.woff2").as_slice(),
        ReadOptions::default(),
    )
    .unwrap();
    let z_lookup = {
        let fl = shared
            .require::<Gsub>()
            .unwrap()
            .table
            .feature_list
            .as_ref()
            .unwrap();
        let zero_idx = fl
            .feature_record
            .iter()
            .find(|r| r.feature_tag == Tag::new(b"zero"))
            .unwrap()
            .feature
            .as_ref()
            .unwrap()
            .lookup_list_index[0];
        zero_idx
    };
    {
        let fl = shared
            .require::<Gsub>()
            .unwrap()
            .table
            .feature_list
            .as_mut()
            .unwrap();
        for rec in &mut fl.feature_record {
            if rec.feature_tag == Tag::new(b"cv01")
                && let Some(feat) = rec.feature.as_mut()
            {
                feat.lookup_list_index.push(z_lookup);
                feat.lookup_count = Some(feat.lookup_list_index.len() as u32);
            }
        }
    }
    let mut cfg = PatchConfig {
        moving_rules: vec!["zero".into()],
        ..Default::default()
    };
    cfg.feature_freeze
        .insert("zero".into(), FreezeStatus::Enable);
    cfg.feature_freeze
        .insert("cv01".into(), FreezeStatus::Enable);
    let out = patch_font(&shared.write(&Default::default()).unwrap(), &cfg).unwrap();
    let mut out = Font::read(out.bytes, Default::default()).unwrap();
    let fl = out
        .require::<Gsub>()
        .unwrap()
        .table
        .feature_list
        .as_ref()
        .unwrap();
    let calt_lookups = &fl
        .feature_record
        .iter()
        .find(|r| r.feature_tag == Tag::new(b"calt"))
        .unwrap()
        .feature
        .as_ref()
        .unwrap()
        .lookup_list_index;
    assert!(!calt_lookups.contains(&z_lookup));
}
#[test]
fn freeze_preserves_glyph_ids_needed_by_pair_positioning() {
    use fontoxide_ttlib::ot::types::{
        Coverage, Lookup, LookupList, PairPos, PairPosFormat1, PairSet, PairValueRecord,
    };
    use fontoxide_ttlib::tables::Gpos;

    for (first, second, blocked) in [(2, 0, true), (0, 2, true), (0, 0, false)] {
        let mut font = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
        let pair = PairPos::Format1(PairPosFormat1 {
            coverage: Some(Box::new(Coverage {
                glyphs: vec![first],
            })),
            pair_set: vec![Some(Box::new(PairSet {
                pair_value_record: vec![PairValueRecord {
                    second_glyph: second,
                    ..Default::default()
                }],
                ..Default::default()
            }))],
            ..Default::default()
        });
        let mut gpos = Gpos::default();
        gpos.table.lookup_list = Some(Box::new(LookupList {
            lookup: vec![Some(Box::new(Lookup {
                lookup_type: 2,
                sub_table: vec![Some(Box::new(LookupSubTable::PairPos(pair)))],
                ..Default::default()
            }))],
            ..Default::default()
        }));
        font.insert(Box::new(gpos));
        let mut cfg = PatchConfig::default();
        cfg.feature_freeze
            .insert("zero".into(), FreezeStatus::Enable);
        let mut warnings = Vec::new();
        maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut warnings).unwrap();
        assert_eq!(warnings.iter().any(|w| w.contains("GPOS")), blocked);
        assert_eq!(
            font.require::<Hmtx>().unwrap().get(1).unwrap().0,
            if blocked { 600 } else { 700 }
        );
    }
}

#[test]
fn freeze_preserves_glyph_ids_needed_by_later_live_gsub() {
    use fontoxide_ttlib::ot::types::{Feature, FeatureRecord, Ligature, LigatureSubst, Lookup};

    for (first_gid, blocked) in [(2u32, true), (0u32, false)] {
        let mut font = Font::read(fixture_bytes("cff_simple.otf"), Default::default()).unwrap();
        let gsub = &mut font.require::<Gsub>().unwrap().table;
        let lig_idx = gsub.lookup_list.as_ref().unwrap().lookup.len() as u16;
        let mut lig = LigatureSubst::default();
        lig.ligatures.insert(
            first_gid,
            vec![Ligature {
                lig_glyph: 0,
                component: vec![0],
                ..Default::default()
            }],
        );
        gsub.lookup_list
            .as_mut()
            .unwrap()
            .lookup
            .push(Some(Box::new(Lookup {
                lookup_type: 4,
                sub_table: vec![Some(Box::new(LookupSubTable::LigatureSubst(lig)))],
                ..Default::default()
            })));
        gsub.feature_list
            .as_mut()
            .unwrap()
            .feature_record
            .push(FeatureRecord {
                feature_tag: Tag::new(b"liga"),
                feature: Some(Box::new(Feature {
                    lookup_list_index: vec![lig_idx],
                    lookup_count: Some(1),
                    ..Default::default()
                })),
            });
        let mut cfg = PatchConfig::default();
        cfg.feature_freeze
            .insert("zero".into(), FreezeStatus::Enable);
        let mut warnings = Vec::new();
        maple_font_core::patch::feature::freeze_features(&mut font, &cfg, &mut warnings).unwrap();
        assert_eq!(warnings.iter().any(|w| w.contains("live GSUB")), blocked);
        assert_eq!(
            font.require::<Hmtx>().unwrap().get(1).unwrap().0,
            if blocked { 600 } else { 700 }
        );
    }
}

fn make_calt_test_font_obj() -> Font {
    use fontoxide_ttlib::ot::types::{Feature, FeatureRecord, Lookup, LookupList, SingleSubst};
    use fontoxide_ttlib::tables::CmapSubtable;

    let mut font = Font::read(fixture_bytes("cff_simple.otf"), ReadOptions::default()).unwrap();
    let names = vec![
        ".notdef",
        "underscore",
        "B",
        "b",
        "U",
        "u",
        "G",
        "g",
        "block_start.bg",
        "block_end.bg",
        "B.bg",
        "U.bg",
        "G.bg",
        "equal_greater.liga",
        "tag_todo.liga",
    ]
    .into_iter()
    .map(String::from)
    .collect::<Vec<_>>();
    font.set_glyph_order(names);

    let mut subtable = CmapSubtable::new(4);
    subtable.platform_id = 3;
    subtable.plat_enc_id = 1;
    subtable.language = Some(0);
    subtable.cmap_mut().insert('_' as u32, 1u32);
    subtable.cmap_mut().insert('B' as u32, 2u32);
    subtable.cmap_mut().insert('b' as u32, 3u32);
    subtable.cmap_mut().insert('U' as u32, 4u32);
    subtable.cmap_mut().insert('u' as u32, 5u32);
    subtable.cmap_mut().insert('G' as u32, 6u32);
    subtable.cmap_mut().insert('g' as u32, 7u32);
    font.insert(Box::new(Cmap {
        table_version: 0,
        tables: vec![subtable],
    }));

    let mut eq_map = BTreeMap::new();
    eq_map.insert(1u32, 13u32); // -> equal_greater.liga
    let mut tag_map = BTreeMap::new();
    tag_map.insert(2u32, 14u32); // -> tag_todo.liga

    let mut gsub = Gsub::default();
    gsub.table.lookup_list = Some(Box::new(LookupList {
        lookup_count: Some(2),
        lookup: vec![
            Some(Box::new(Lookup {
                lookup_type: 1,
                sub_table_count: Some(1),
                sub_table: vec![Some(Box::new(LookupSubTable::SingleSubst(SingleSubst {
                    mapping: eq_map,
                    dont_share: false,
                })))],
                ..Default::default()
            })),
            Some(Box::new(Lookup {
                lookup_type: 1,
                sub_table_count: Some(1),
                sub_table: vec![Some(Box::new(LookupSubTable::SingleSubst(SingleSubst {
                    mapping: tag_map,
                    dont_share: false,
                })))],
                ..Default::default()
            })),
        ],
    }));
    gsub.table.feature_list = Some(Box::new(fontoxide_ttlib::ot::types::FeatureList {
        feature_count: Some(1),
        feature_record: vec![FeatureRecord {
            feature_tag: Tag::new(b"calt"),
            feature: Some(Box::new(Feature {
                lookup_list_index: vec![0, 1],
                lookup_count: Some(2),
                ..Default::default()
            })),
        }],
    }));
    font.insert(Box::new(gsub));
    font
}

#[test]
fn calt_remove_tag_liga_and_custom_tag_interaction() {
    let mut font = make_calt_test_font_obj();
    let cfg = PatchConfig {
        remove_tag_liga: true,
        custom_tag: vec![maple_font_core::CustomTagRule {
            source: "_bug_".into(),
            target: "[bug]".into(),
        }],
        ..PatchConfig::default()
    };
    let mut warnings = Vec::new();
    maple_font_core::patch::calt::remove_calt_ligatures(&mut font, &cfg, &mut warnings).unwrap();
    maple_font_core::patch::calt::inject_custom_tags(&mut font, &cfg, &mut warnings).unwrap();
    assert!(warnings.iter().any(|w| w.contains("Skipped custom_tag")));
    let calt = font
        .get::<Gsub>()
        .unwrap()
        .unwrap()
        .table
        .feature_list
        .as_ref()
        .unwrap()
        .feature_record[0]
        .feature
        .as_ref()
        .unwrap()
        .lookup_list_index
        .clone();
    assert_eq!(calt, vec![0], "tag_todo.liga lookup 1 should be removed");
}

#[test]
fn calt_custom_tag_injection_adds_chaining_lookups() {
    let mut font = make_calt_test_font_obj();
    let cfg = PatchConfig {
        custom_tag: vec![maple_font_core::CustomTagRule {
            source: "_bug_".into(),
            target: "[bug]".into(),
        }],
        ..PatchConfig::default()
    };
    let mut warnings = Vec::new();
    maple_font_core::patch::calt::inject_custom_tags(&mut font, &cfg, &mut warnings).unwrap();
    assert!(warnings.is_empty(), "unexpected warnings: {warnings:?}");
    let gsub = font.get::<Gsub>().expect("get gsub").expect("has gsub");
    let lookup_count = gsub
        .table
        .lookup_list
        .as_ref()
        .map(|l| l.lookup.len())
        .unwrap_or(0);
    assert_eq!(
        lookup_count, 12,
        "expected 2 existing + 5 SingleSubst + 5 ChainContextSubst lookups"
    );
    let calt = gsub.table.feature_list.as_ref().unwrap().feature_record[0]
        .feature
        .as_ref()
        .unwrap()
        .lookup_list_index
        .clone();
    assert_eq!(calt.len(), 7, "expected 2 existing + 5 outer chain lookups");
}

#[test]
fn calt_custom_tag_skips_gracefully_without_calt() {
    let bytes = nf_base_font_bytes();
    let cfg = PatchConfig {
        custom_tag: vec![maple_font_core::CustomTagRule {
            source: "_bug_".into(),
            target: "[bug]".into(),
        }],
        ..PatchConfig::default()
    };
    let result = patch_font(&bytes, &cfg).expect("patch nf base without calt");
    assert!(
        result
            .warnings
            .iter()
            .any(|w| w.contains("calt feature is absent or empty")),
        "warnings were: {:?}",
        result.warnings
    );
}
