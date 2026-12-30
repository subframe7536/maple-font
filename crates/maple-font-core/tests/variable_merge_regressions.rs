#![cfg(feature = "cjk")]

use fontoxide_ttlib::ot::types::{VarData, VarRegion, VarRegionAxis, VarRegionList, VarStore};
use fontoxide_ttlib::tables::glyf::Number;
use fontoxide_ttlib::tables::tuple_variation::Delta;
use fontoxide_ttlib::tables::{Cmap, Gvar, Hvar, Os2, Vhea, Vmtx, Vvar};
use fontoxide_ttlib::{Font, Tag};
use maple_font_core::cjk::{merge_masters_into_vf, merge_vf};

const VF: &[u8] = include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
const NF: &[u8] = include_bytes!("../../../sources/MapleMono-NF-Base.ttf");

fn read(bytes: &[u8]) -> Font {
    Font::read(bytes, Default::default()).unwrap()
}

// The shipped VF maps every glyph's HVAR advance to item 0, originally a zero delta.
fn with_advance_delta(vertical: bool, delta: i64) -> Font {
    let mut font = read(VF);
    let store = Some(Box::new(VarStore {
        format: 1,
        var_region_list: Some(Box::new(VarRegionList {
            region_axis_count: Some(1),
            region: vec![VarRegion {
                var_region_axis: vec![VarRegionAxis {
                    start_coord: 0.,
                    peak_coord: 1.,
                    end_coord: 1.,
                }],
            }],
            ..Default::default()
        })),
        var_data: vec![Some(Box::new(VarData {
            var_region_index: vec![0],
            item: vec![vec![delta]],
            ..Default::default()
        }))],
        ..Default::default()
    }));
    if vertical {
        let mut table = Vvar::default();
        table.version = 0x10000;
        table.adv_height_map = font.require::<Hvar>().unwrap().adv_width_map.clone();
        table.var_store = store;
        let count = font.glyph_count().unwrap() as u32;
        font.insert(Box::new(Vmtx {
            metrics: (0..count).map(|gid| (gid, (1200, 0))).collect(),
            ..Default::default()
        }));
        font.insert(Box::new(Vhea {
            table_version: 0x10000,
            ..Default::default()
        }));
        font.insert(Box::new(table));
    } else {
        font.require::<Hvar>().unwrap().var_store = store;
    }
    font
}

fn add_codepoint(font: &mut Font, cp: u32) {
    for table in &mut font.require::<Cmap>().unwrap().tables {
        if table.is_unicode() && matches!(table.format, 4 | 12) {
            table.cmap_mut().insert(cp, 1);
        }
    }
}

#[test]
fn static_merge_rejects_incomplete_vertical_metrics() {
    let mut base = with_advance_delta(true, 0);
    for tag in [b"fvar", b"gvar", b"HVAR", b"VVAR", b"avar", b"STAT"] {
        base.remove(Tag::new(tag));
    }
    let bytes = base.write(&Default::default()).unwrap();
    let err = maple_font_core::cjk::merge_ttfonts(&bytes, NF, false).unwrap_err();
    assert!(err.to_string().contains("vmtx"), "{err}");
}

#[test]
fn noop_preserves_advance_deltas_and_additions_fail_explicitly() {
    for (vertical, tag) in [(false, b"HVAR"), (true, b"VVAR")] {
        let mut font = with_advance_delta(vertical, 100);
        let bytes = font.write(&Default::default()).unwrap();
        let original_table = read(&bytes).table_data(Tag::new(tag)).unwrap();
        for result in [
            merge_vf(&bytes, &bytes),
            merge_masters_into_vf(&bytes, VF, VF, VF, "wght"),
        ] {
            let result = result.unwrap();
            assert!(result.added_glyphs.is_empty());
            assert_eq!(result.added_codepoints, 0);
            assert_eq!(
                read(&result.bytes).table_data(Tag::new(tag)).unwrap(),
                original_table
            );
        }

        let mut donor = read(VF);
        add_codepoint(&mut donor, 0x41);
        let donor = donor.write(&Default::default()).unwrap();
        let err = merge_masters_into_vf(VF, &donor, &donor, &donor, "wght").unwrap_err();
        assert!(err.to_string().contains("must be static"), "{err}");
        add_codepoint(&mut font, 0x41);
        let varying_donor = font.write(&Default::default()).unwrap();
        for (result, role) in [
            (merge_vf(&bytes, &donor), "base font"),
            (merge_vf(VF, &varying_donor), "extra font"),
            (
                merge_masters_into_vf(&bytes, NF, NF, NF, "wght"),
                "base font",
            ),
        ] {
            let err = result.unwrap_err().to_string();
            assert!(
                err.contains(role) && err.contains(std::str::from_utf8(tag).unwrap()),
                "{err}"
            );
        }
    }
}

#[test]
fn zero_metric_store_must_not_expose_masked_phantom_advances() {
    for (vertical, tag) in [(false, "HVAR"), (true, "VVAR")] {
        let mut base = with_advance_delta(vertical, 0);
        let gid = base.glyph_id("uni2160").unwrap();
        let vars = base
            .require::<Gvar>()
            .unwrap()
            .variations
            .iter_mut()
            .find(|(id, _)| *id == gid)
            .unwrap();
        let coords = &mut vars
            .1
            .iter_mut()
            .find(|v| v.axes["wght"].1 > 0.)
            .unwrap()
            .coordinates;
        let i = coords.len() - if vertical { 1 } else { 3 };
        coords[i] = Some(if vertical {
            Delta::Point(Number::Int(0), Number::Int(-100))
        } else {
            Delta::Point(Number::Int(100), Number::Int(0))
        });
        let bytes = base.write(&Default::default()).unwrap();
        let err = merge_masters_into_vf(&bytes, NF, NF, NF, "wght").unwrap_err();
        assert!(
            err.to_string()
                .contains(&format!("{tag} masks a nonzero gvar advance")),
            "{err}"
        );
        add_codepoint(&mut base, 0x41);
        let donor = base.write(&Default::default()).unwrap();
        let err = merge_vf(VF, &donor).unwrap_err();
        assert!(
            err.to_string()
                .contains(&format!("extra font {tag} masks a nonzero gvar advance")),
            "{err}"
        );
    }
}

#[test]
fn additions_cannot_leave_base_vertical_metrics_shorter_than_glyph_order() {
    let bytes = with_advance_delta(true, 0)
        .write(&Default::default())
        .unwrap();
    let mut donor = read(VF);
    add_codepoint(&mut donor, 0x41);
    let donor = donor.write(&Default::default()).unwrap();
    for result in [
        merge_vf(&bytes, &donor),
        merge_masters_into_vf(&bytes, NF, NF, NF, "wght"),
    ] {
        let err = result.unwrap_err().to_string();
        assert!(err.contains("vmtx"), "{err}");
    }
}

#[test]
fn master_merge_recalculates_unicode_and_codepage_coverage() {
    let mut base = read(VF);
    // Japanese is already present in cmap; force a stale codepage bit to ensure
    // both fields are recomputed rather than just preserving base metadata.
    let os2 = base.require::<Os2>().unwrap();
    assert!(!os2.unicode_ranges().contains(&90));
    os2.set_code_page_ranges([0]).unwrap();
    let bytes = base.write(&Default::default()).unwrap();
    let merged = merge_masters_into_vf(&bytes, NF, NF, NF, "wght").unwrap();
    let mut font = read(&merged.bytes);
    let os2 = font.require::<Os2>().unwrap();
    assert!(os2.unicode_ranges().contains(&90));
    assert_eq!(os2.code_page_ranges(), [17].into_iter().collect());
    assert!(!font.contains(Tag::new(b"HVAR")));
}
