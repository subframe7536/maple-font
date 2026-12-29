#![cfg(feature = "cjk")]

use fontoxide_ttlib::tables::glyf::{ComponentPlacement, Glyph, GlyphComponent, Number};
use fontoxide_ttlib::tables::tt_program::Program;
use fontoxide_ttlib::tables::{Glyf, Head, Hhea, Hmtx, Loca, Maxp};
use fontoxide_ttlib::{Font, ReadOptions};
use maple_font_core::cjk::{CjkTransformConfig, change_glyph_width_or_scale};

fn component(child: u32, dx: i64) -> Glyph {
    Glyph {
        number_of_contours: -1,
        components: vec![GlyphComponent {
            glyph: child,
            flags: 0,
            placement: ComponentPlacement::Offset {
                x: Number::Int(dx),
                y: Number::Int(0),
            },
            transform: None,
        }],
        ..Default::default()
    }
}

fn fixture() -> Vec<u8> {
    let simple = Glyph {
        number_of_contours: 1,
        coordinates: vec![(30., 0.), (30., 50.), (80., 50.), (80., 0.)],
        end_pts_of_contours: vec![3],
        flags: vec![1; 4],
        program: Some(Program::from_bytecode(&[])),
        ..Default::default()
    };
    let entries = [
        (Glyph::default(), (500, 0)),
        (simple, (500, 30)),
        (component(1, 20), (1000, 50)),
        (component(2, 10), (500, 55)),
        (component(3, 5), (500, 62)),
        (component(2, 30), (500, 77)),
        (component(2, 20), (1000, 70)),
    ];
    let mut font = Font::new();
    let mut glyf = Glyf::default();
    let mut hmtx = Hmtx::default();
    let names = (0..entries.len())
        .map(|i| {
            if i == 0 {
                ".notdef".to_owned()
            } else {
                format!("g{i}")
            }
        })
        .collect();
    font.set_glyph_order(names);
    font.insert(Box::new(Maxp {
        table_version: 0x10000,
        num_glyphs: entries.len() as u32,
        ..Default::default()
    }));
    for (gid, (glyph, metric)) in entries.into_iter().enumerate() {
        glyf.glyphs.insert(gid as u32, glyph);
        hmtx.set(gid as u32, metric);
    }
    font.insert(Box::new(Head {
        table_version: 1.,
        magic_number: 0x5f0f3cf5,
        units_per_em: 1000,
        ..Default::default()
    }));
    font.insert(Box::new(Hhea {
        table_version: 0x10000,
        ..Default::default()
    }));
    font.insert(Box::new(Loca::default()));
    font.insert(Box::new(glyf));
    font.insert(Box::new(hmtx));
    font.write(&Default::default()).unwrap()
}

fn points(font: &mut Font, gid: u32) -> Vec<(f64, f64)> {
    let order = font.glyph_order().unwrap().clone();
    font.require::<Glyf>()
        .unwrap()
        .coordinates(gid, &order, false)
        .unwrap()
        .0
}

#[test]
fn composite_only_offset_change_refreshes_bounds_and_lsb() {
    let bytes = change_glyph_width_or_scale(&fixture(), &CjkTransformConfig::default()).unwrap();
    let mut font = Font::read(bytes, ReadOptions::default()).unwrap();
    for (gid, min) in [(2, 150), (6, 170)] {
        let glyph = &font.require::<Glyf>().unwrap().glyphs[&gid];
        assert!(glyph.is_composite());
        assert_eq!(glyph.x_min, min);
        assert_eq!(
            font.require::<Hmtx>().unwrap().get(gid),
            Some((1200, min as i16))
        );
    }
}

#[test]
fn unmatched_composites_keep_original_outline_and_metrics_across_shared_subtrees() {
    let bytes = fixture();
    let mut before = Font::read(bytes.clone(), ReadOptions::default()).unwrap();
    let output = change_glyph_width_or_scale(&bytes, &CjkTransformConfig::default()).unwrap();
    let mut after = Font::read(output, ReadOptions::default()).unwrap();
    assert_ne!(points(&mut after, 2), points(&mut before, 2));
    for gid in [3, 4, 5] {
        assert_eq!(
            points(&mut after, gid),
            points(&mut before, gid),
            "gid {gid}"
        );
        assert_eq!(
            after.require::<Hmtx>().unwrap().get(gid),
            before.require::<Hmtx>().unwrap().get(gid),
            "gid {gid}"
        );
    }
    // The shared boundary is detached once; compatible ancestors can stay composite.
    assert!(after.require::<Glyf>().unwrap().glyphs[&4].is_composite());
}

#[test]
fn zero_width_special_glyph_scales_matching_python() {
    let mut font = Font::read(fixture(), ReadOptions::default()).unwrap();
    let name = font.glyph_order().unwrap().name(1).into_owned();
    font.require::<Hmtx>().unwrap().set(1, (0, 30));
    let cfg = CjkTransformConfig {
        match_width: 1000,
        target_width: 1200,
        scale_factor: (1.0, 1.0),
        special_names: vec![name],
        ..Default::default()
    };
    let output =
        change_glyph_width_or_scale(&font.write(&Default::default()).unwrap(), &cfg).unwrap();
    let mut after = Font::read(output, ReadOptions::default()).unwrap();
    let g1 = &after.require::<Glyf>().unwrap().glyphs[&1];
    assert_eq!(g1.x_min, 36);
    assert_eq!(after.require::<Hmtx>().unwrap().get(1), Some((0, 36)));
}
