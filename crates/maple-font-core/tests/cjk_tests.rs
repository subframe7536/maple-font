#![cfg(feature = "cjk")]

use std::collections::BTreeMap;
use std::path::PathBuf;

use fontoxide_ttlib::tables::{Cmap, Fvar, Head};
use fontoxide_ttlib::{Font, ReadOptions};
use maple_font_core::cjk::{
    InstanceSpec, instantiate_variable_font, instantiate_variable_font_batch, merge_ttfonts,
};

fn read_fixture(rel: &str) -> Vec<u8> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .join(rel);
    std::fs::read(&path).unwrap_or_else(|e| panic!("failed to read {rel}: {e}"))
}

#[test]
fn instantiate_single_static_font_and_scale_upem() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut axes = BTreeMap::new();
    axes.insert("wght".into(), 400.0);
    let spec = InstanceSpec {
        axes,
        optimize: true,
        make_static: true,
        target_upem: Some(2048),
        ..InstanceSpec::default()
    };

    let out = instantiate_variable_font(&vf_bytes, &spec).expect("instantiate vf");
    let mut font = Font::read(out, ReadOptions::default()).expect("read static instance");
    assert!(!font.has::<Fvar>(), "static instance should drop fvar");
    let upem = font
        .get::<Head>()
        .expect("head")
        .expect("has head")
        .units_per_em;
    assert_eq!(upem, 2048);
}

#[test]
fn instantiate_batch_produces_deterministic_results() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let specs: Vec<InstanceSpec> = [100.0, 400.0, 700.0, 800.0]
        .into_iter()
        .map(|w| {
            let mut axes = BTreeMap::new();
            axes.insert("wght".into(), w);
            InstanceSpec {
                axes,
                ..InstanceSpec::default()
            }
        })
        .collect();

    let run1 = instantiate_variable_font_batch(&vf_bytes, &specs).expect("batch 1");
    let run2 = instantiate_variable_font_batch(&vf_bytes, &specs).expect("batch 2");
    assert_eq!(run1.len(), 4);
    assert_eq!(run1, run2);
}

#[test]
fn merge_ttfonts_merges_static_instance_into_nf_base() {
    let base = read_fixture("sources/MapleMono-NF-Base.ttf");
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut axes = BTreeMap::new();
    axes.insert("wght".into(), 400.0);
    let extra = instantiate_variable_font(
        &vf_bytes,
        &InstanceSpec {
            axes,
            ..InstanceSpec::default()
        },
    )
    .expect("instantiate extra");

    let base_count = Font::read(base.clone(), ReadOptions::default())
        .expect("read base")
        .glyph_count()
        .expect("glyph count");

    let merged = merge_ttfonts(&base, &extra, true).expect("merge_ttfonts");
    let mut merged_font = Font::read(merged.bytes, ReadOptions::default()).expect("read merged");
    assert_eq!(
        merged_font.glyph_count().expect("merged glyph count"),
        base_count + merged.added_glyphs.len()
    );
    assert!(!merged.added_glyphs.is_empty());
    let cmap = merged_font
        .get::<Cmap>()
        .expect("cmap")
        .expect("has cmap")
        .get_best_cmap(&[(3, 10), (3, 1)])
        .cloned()
        .expect("best cmap");
    assert!(cmap.len() >= merged.added_codepoints);
}

#[test]
fn merge_ttfonts_rejects_mismatched_upem() {
    let base = read_fixture("sources/MapleMono-NF-Base.ttf");
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut axes = BTreeMap::new();
    axes.insert("wght".into(), 400.0);
    let extra = instantiate_variable_font(
        &vf_bytes,
        &InstanceSpec {
            axes,
            target_upem: Some(2048),
            ..InstanceSpec::default()
        },
    )
    .expect("instantiate extra 2048");

    let err = merge_ttfonts(&base, &extra, false).expect_err("should reject mismatched UPEM");
    assert!(err.to_string().contains("unitsPerEm"));
}
