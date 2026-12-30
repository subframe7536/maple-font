use std::collections::BTreeMap;

use fontoxide_ttlib::Font;
use fontoxide_ttlib::cff::dict::Value as CffValue;
use fontoxide_ttlib::tables::{Cff, Cmap, Fvar, Name, Os2};
use maple_font_core::{PatchConfig, patch_font};

const CFF: &[u8] = include_bytes!("fixtures/cff_simple.otf");
const VF: &[u8] = include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");

#[test]
fn rename_keeps_unicode_display_names_and_matching_ascii_postscript_identifiers() {
    for family in ["Maple(Test)", "枫叶", &"A".repeat(80)] {
        let result = patch_font(
            CFF,
            &PatchConfig {
                family_name: Some(family.into()),
                ..Default::default()
            },
        )
        .unwrap();
        let mut font = Font::read(result.bytes, Default::default()).unwrap();
        let name = font.require::<Name>().unwrap();
        assert_eq!(name.get_debug_name(1).unwrap(), family);
        assert_eq!(name.get_debug_name(4).unwrap(), format!("{family} Regular"));
        let ps = name.get_debug_name(6).unwrap();
        assert!(
            ps.ends_with("-Regular") && !ps.starts_with('-') && ps.len() <= 63,
            "{ps}"
        );
        assert!(
            ps.chars()
                .all(|c| c.is_ascii_graphic() && !"[](){}<>/%".contains(c))
        );
        if family == "Maple(Test)" {
            assert_eq!(ps, "MapleTest-Regular");
        }
        let cff = &font.require::<Cff>().unwrap().cff;
        assert_eq!(cff.font_names[0], ps);
        for key in ["FamilyName", "FullName"] {
            let Some(CffValue::Str(value)) = cff.top_dicts[0].values.get(key) else {
                panic!("missing CFF {key}")
            };
            assert!(value.is_ascii() && !value.is_empty(), "{key}: {value}");
        }
    }
}

#[test]
fn reject_line_heights_that_round_to_zero_or_overflow() {
    for line_height in [0.000001, 100000.0] {
        let cfg = PatchConfig {
            line_height,
            ..Default::default()
        };
        assert!(
            patch_font(VF, &cfg)
                .unwrap_err()
                .to_string()
                .contains("line_height")
        );
    }
}

#[test]
fn rename_upright_cjk_variable_preserves_style_and_variable_marker() {
    let mut font = Font::read(VF, Default::default()).unwrap();
    let name = font.require::<Name>().unwrap();
    for (id, value) in [
        (2, "Regular"),
        (3, "Original;Variable;+calt;"),
        (6, "Original-NF-CN"),
        (17, "Regular"),
        (300, "Original-NF-CN-Thin"),
    ] {
        name.set_name(value, id, 3, 1, 0x409);
    }
    font.require::<Fvar>().unwrap().instances[0].postscript_name_id = 300;
    let result = patch_font(
        &font.write(&Default::default()).unwrap(),
        &PatchConfig {
            family_name: Some("Renamed".into()),
            ..Default::default()
        },
    )
    .unwrap();
    let mut out = Font::read(result.bytes, Default::default()).unwrap();
    let name = out.require::<Name>().unwrap();
    assert_eq!(name.get_debug_name(4).unwrap(), "Renamed Regular");
    assert_eq!(name.get_debug_name(300).unwrap(), "Renamed-Thin");
    assert_eq!(
        name.get_debug_name(3).unwrap().matches("Variable;").count(),
        1
    );
}

#[test]
fn variable_postscript_prefix_and_instance_names_are_portable() {
    let mut font = Font::read(VF, Default::default()).unwrap();
    let name = font.require::<Name>().unwrap();
    name.set_name("Original-Italic".to_string(), 6, 3, 1, 0x409);
    name.set_name("Original".to_string(), 25, 0, 3, 0);
    name.set_name("Original-ThinItalic".to_string(), 300, 3, 1, 0x409);
    font.require::<Fvar>().unwrap().instances[0].postscript_name_id = 300;
    let out = patch_font(
        &font.write(&Default::default()).unwrap(),
        &PatchConfig {
            family_name: Some("Maple-(Test)枫".into()),
            ..Default::default()
        },
    )
    .unwrap();
    let mut out = Font::read(out.bytes, Default::default()).unwrap();
    let name = out.require::<Name>().unwrap();
    assert_eq!(name.get_debug_name(6).unwrap(), "Maple-TestU67ABU-Italic");
    assert_eq!(
        name.get_debug_name(300).unwrap(),
        "Maple-TestU67ABU-ThinItalic"
    );
    let prefixes: Vec<_> = name.names.iter().filter(|r| r.name_id == 25).collect();
    assert!(prefixes.len() >= 2);
    assert!(
        prefixes
            .iter()
            .all(|r| r.to_str_lossy() == "MapleTestU67ABUItalic")
    );
}

#[test]
fn aliasing_accepts_all_unicode_base_encodings_and_warns_on_symbol_only_fonts() {
    let cfg = PatchConfig {
        codepoint_alias: BTreeMap::from([("0x0041".into(), "0x0030".into())]),
        ..Default::default()
    };
    for (platform, encoding, format) in [
        (0, 0, 4),
        (0, 1, 4),
        (0, 2, 4),
        (0, 3, 4),
        (0, 4, 12),
        (0, 6, 13),
        (3, 1, 4),
        (3, 10, 12),
        (3, 0, 4),
    ] {
        let mut font = Font::read(CFF, Default::default()).unwrap();
        let cmap = font.require::<Cmap>().unwrap();
        let mut table = fontoxide_ttlib::tables::CmapSubtable::new(format);
        table.platform_id = platform;
        table.plat_enc_id = encoding;
        table.language = Some(0);
        table.cmap_mut().insert(0x30, 1);
        cmap.tables = vec![table];
        let result = patch_font(&font.write(&Default::default()).unwrap(), &cfg).unwrap();
        let mut out = Font::read(result.bytes, Default::default()).unwrap();
        let aliases = &out.require::<Cmap>().unwrap().tables[0].cmap;
        if (platform, encoding) == (3, 0) {
            assert!(
                result
                    .warnings
                    .iter()
                    .any(|w| w.contains("no supported Unicode cmap"))
            );
            assert!(!aliases.contains_key(&0x41));
        } else {
            assert!(result.warnings.is_empty(), "{:?}", result.warnings);
            assert_eq!(
                aliases.get(&0x41),
                Some(&1),
                "platform {platform}, encoding {encoding}"
            );
        }
    }
}

#[test]
fn legacy_weights_follow_static_style_instead_of_remapped_weight_numbers() {
    let cfg = PatchConfig {
        weight_mapping: BTreeMap::from([
            ("extralight".into(), 140),
            ("light".into(), 170),
            ("regular".into(), 200),
        ]),
        legacy_thin_weight_class: true,
        ..Default::default()
    };
    for (style, expected) in [
        ("Regular", 200),
        ("Thin", 250),
        ("ExtraLightItalic", 275),
        ("Light", 170),
    ] {
        let mut font = Font::read(CFF, Default::default()).unwrap();
        font.require::<Name>()
            .unwrap()
            .set_name(format!("Example-{style}"), 6, 3, 1, 0x409);
        let out = patch_font(&font.write(&Default::default()).unwrap(), &cfg).unwrap();
        let mut out = Font::read(out.bytes, Default::default()).unwrap();
        assert_eq!(
            out.require::<Os2>().unwrap().us_weight_class,
            expected,
            "{style}"
        );
    }
    let result = patch_font(VF, &cfg).unwrap();
    let mut out = Font::read(result.bytes, Default::default()).unwrap();
    let wght = out
        .require::<Fvar>()
        .unwrap()
        .axes
        .iter()
        .find(|a| a.tag() == fontoxide_ttlib::Tag::new(b"wght"))
        .unwrap();
    assert_eq!(wght.default_value, 200.);
    assert_eq!(out.require::<Os2>().unwrap().us_weight_class, 200);
}

#[test]
fn append_freeze_suffix_only_inserts_separator_and_caps_id_25() {
    let mut font = Font::read(VF, Default::default()).unwrap();
    let name = font.require::<Name>().unwrap();
    name.set_name("Original".to_string(), 3, 3, 1, 0x409);
    name.set_name("Original-Italic".to_string(), 6, 3, 1, 0x409);
    let long_family = "A".repeat(80);
    let mut cfg = PatchConfig {
        family_name: Some(long_family),
        append_freeze_suffix_only: true,
        ..Default::default()
    };
    cfg.feature_freeze
        .insert("zero".into(), maple_font_core::config::FreezeStatus::Enable);
    let out = patch_font(&font.write(&Default::default()).unwrap(), &cfg).unwrap();
    let mut out = Font::read(out.bytes, Default::default()).unwrap();
    let name = out.require::<Name>().unwrap();
    assert_eq!(
        name.get_name(3, 3, 1, Some(0x409)).unwrap().to_str_lossy(),
        "Original;+zero;"
    );
    let prefix = name.get_name(25, 3, 1, Some(0x409)).unwrap().to_str_lossy();
    assert_eq!(prefix.len(), 63);
    assert!(prefix.ends_with("Italic"));
}
