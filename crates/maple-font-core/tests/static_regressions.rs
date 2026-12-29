#![cfg(feature = "cjk")]

use fontoxide_ttlib::tables::{Cmap, Glyf, Hmtx};
use fontoxide_ttlib::{Font, ReadOptions};
use maple_font_core::PatchError;
use maple_font_core::cjk::{convert_cff_fonts_to_glyf, merge_ttfonts, remove_overlaps_font};

const VF: &[u8] = include_bytes!("../../../sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");

fn small_static_font() -> Vec<u8> {
    convert_cff_fonts_to_glyf(&[include_bytes!("fixtures/cff_simple.otf").to_vec()])
        .unwrap()
        .pop()
        .unwrap()
}

#[test]
fn static_merge_rejects_either_variable_input() {
    let ttf = small_static_font();
    for (base, extra, role) in [(VF, &ttf[..], "base"), (&ttf[..], VF, "extra")] {
        let Err(PatchError::InvalidConfig(message)) = merge_ttfonts(base, extra, false) else {
            panic!("expected an actionable error for variable {role}");
        };
        assert!(
            message.contains(role)
                && message.contains("merge_vf")
                && message.contains("merge_masters_into_vf"),
            "{message}"
        );
    }
}

#[test]
fn remove_overlaps_rejects_variable_fonts_before_processing_glyphs() {
    for ignore_errors in [false, true] {
        let Err(PatchError::InvalidConfig(message)) =
            remove_overlaps_font(VF, Some(vec![".notdef".into()]), true, ignore_errors)
        else {
            panic!("expected an actionable error for variable outlines");
        };
        assert!(
            message.contains("static") && message.contains("instantiate"),
            "{message}"
        );
    }
}

#[test]
fn static_merge_removes_unflagged_contour_overlaps_only_on_request() {
    let base = small_static_font();
    let mut extra = Font::read(base.clone(), ReadOptions::default()).unwrap();
    let source = extra.get_best_cmap(&[(3, 1)]).unwrap().unwrap()[&0x30];
    // A new codepoint for a shared glyph makes the merge copy this outline.
    for subtable in &mut extra.require::<Cmap>().unwrap().tables {
        if subtable.is_unicode() {
            std::sync::Arc::make_mut(&mut subtable.cmap).insert(0x31, source);
        }
    }
    let glyph = extra
        .require::<Glyf>()
        .unwrap()
        .glyphs
        .get_mut(&source)
        .unwrap();
    glyph.data = None;
    glyph.number_of_contours = 2;
    glyph.coordinates = vec![
        (0., 0.),
        (0., 100.),
        (100., 100.),
        (100., 0.),
        (50., 0.),
        (50., 100.),
        (150., 100.),
        (150., 0.),
    ];
    glyph.end_pts_of_contours = vec![3, 7];
    glyph.flags = vec![1; 8];
    extra.require::<Hmtx>().unwrap().set(source, (600, 0));
    let extra_bytes = extra.write(&Default::default()).unwrap();

    for (remove, count) in [(false, 2), (true, 1)] {
        let merged = merge_ttfonts(&base, &extra_bytes, remove).unwrap();
        let mut font = Font::read(merged.bytes, ReadOptions::default()).unwrap();
        let gid = font.get_best_cmap(&[(3, 1)]).unwrap().unwrap()[&0x31];
        let glyph = &font.require::<Glyf>().unwrap().glyphs[&gid];
        assert_eq!(glyph.number_of_contours, count);
        assert_eq!(
            (glyph.x_min, glyph.y_min, glyph.x_max, glyph.y_max),
            (0, 0, 150, 100)
        );
    }
}
