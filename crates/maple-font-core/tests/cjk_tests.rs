#![cfg(feature = "cjk")]

use std::collections::BTreeMap;
use std::path::PathBuf;

use fontoxide_ttlib::tables::{Cmap, Fvar, Head, Hhea, Hmtx, Os2};
use fontoxide_ttlib::{Font, ReadOptions, Tag};
use maple_font_core::cjk::{
    CjkTransformConfig, InstanceSpec, SourceMasterTransform, change_glyph_width_or_scale,
    convert_cff_fonts_to_glyf, instantiate_cff2_masters_to_glyf_files, instantiate_variable_font,
    instantiate_variable_font_batch, instantiate_variable_font_batch_to_files,
    merge_masters_into_vf, merge_masters_into_vf_files, merge_ttfonts, merge_ttfonts_files,
    merge_vf, merge_vf_files,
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

#[test]
fn merge_vf_self_merge_is_valid_and_preserves_glyphs() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let before = Font::read(vf_bytes.clone(), ReadOptions::default())
        .expect("read vf")
        .glyph_count()
        .expect("glyph count");
    let res = merge_vf(&vf_bytes, &vf_bytes).expect("self merge vf");
    assert_eq!(res.added_glyphs.len(), 0);
    assert_eq!(res.added_codepoints, 0);
    let after = Font::read(res.bytes, ReadOptions::default())
        .expect("read merged vf")
        .glyph_count()
        .expect("glyph count");
    assert_eq!(after, before);
}

#[test]
fn merge_masters_into_vf_adds_static_nf_glyphs_to_vf() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let nf_base = read_fixture("sources/MapleMono-NF-Base.ttf");
    let before = Font::read(vf_bytes.clone(), ReadOptions::default())
        .expect("read vf")
        .glyph_count()
        .expect("glyph count");
    let res = merge_masters_into_vf(&vf_bytes, &nf_base, &nf_base, &nf_base, "wght")
        .expect("merge static nf into vf");
    assert!(!res.added_glyphs.is_empty());
    let after = Font::read(res.bytes, ReadOptions::default())
        .expect("read merged vf")
        .glyph_count()
        .expect("glyph count");
    assert_eq!(after, before + res.added_glyphs.len());
}

#[test]
fn convert_cff_fonts_to_glyf_passes_through_ttf_unchanged() {
    let nf_base = read_fixture("sources/MapleMono-NF-Base.ttf");
    let out = convert_cff_fonts_to_glyf(std::slice::from_ref(&nf_base)).expect("passthrough ttf");
    assert_eq!(out.len(), 1);
    assert_eq!(out[0], nf_base);
}

#[test]
fn change_glyph_width_or_scale_widens_and_scales_cjk_instance() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut axes = BTreeMap::new();
    axes.insert("wght".into(), 400.0);
    let static_bytes = instantiate_variable_font(
        &vf_bytes,
        &InstanceSpec {
            axes,
            ..InstanceSpec::default()
        },
    )
    .expect("instantiate cjk static");

    let mut before_font = Font::read(static_bytes.clone(), ReadOptions::default()).expect("read");
    let matched_before: Vec<u32> = before_font
        .get::<Hmtx>()
        .expect("hmtx")
        .expect("has hmtx")
        .metrics
        .iter()
        .filter(|&(_, &(w, _))| w == 1200)
        .map(|(&gid, _)| gid)
        .collect();
    assert!(
        !matched_before.is_empty(),
        "expected glyphs with width 1200"
    );

    let config = CjkTransformConfig {
        match_width: 1200,
        target_width: 1000,
        scale_factor: (0.9, 1.0),
        scale_punctuation_factor: Some((0.85, 0.95)),
        ..CjkTransformConfig::default()
    };
    let transformed = change_glyph_width_or_scale(&static_bytes, &config).expect("transform cjk");
    let mut after_font = Font::read(transformed, ReadOptions::default()).expect("read transformed");
    let hhea = after_font
        .get::<Hhea>()
        .expect("hhea")
        .expect("has hhea")
        .clone();
    let hmtx = after_font.get::<Hmtx>().expect("hmtx").expect("has hmtx");
    for gid in &matched_before {
        let (w, _) = hmtx.get(*gid).expect("glyph metric");
        assert_eq!(w, 1000, "gid {gid} should be narrowed to 1000");
    }
    assert_eq!(hhea.advance_width_max, 1000);
}

#[test]
fn instantiate_with_fused_source_master_transform() {
    let vf_bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut axes = BTreeMap::new();
    axes.insert("wght".into(), 400.0);
    let spec = InstanceSpec {
        axes,
        optimize: false,
        make_static: true,
        target_upem: Some(1000),
        transform: Some(SourceMasterTransform {
            target_advance_width: 1200,
            x_scale: 0.95,
            y_scale: 0.98,
            x_shift: 10,
            y_shift: -5,
            convert_cff_to_glyf: true,
            zero_width_codepoints: Vec::new(),
        }),
        ..InstanceSpec::default()
    };

    let out = instantiate_variable_font(&vf_bytes, &spec).expect("fused instantiate");
    let mut font = Font::read(out, ReadOptions::default()).expect("read fused output");
    assert!(!font.has::<Fvar>());
    assert!(!font.contains(Tag::new(b"HVAR")));
    let hhea = font.get::<Hhea>().expect("hhea").expect("has hhea").clone();
    assert_eq!(hhea.advance_width_max, 1200);
    let os2 = font.get::<Os2>().expect("os2").expect("has os2");
    assert_eq!(os2.x_avg_char_width, 600);
    let hmtx = font.get::<Hmtx>().expect("hmtx").expect("has hmtx");
    let (notdef_w, _) = hmtx.get(0).expect(".notdef metric");
    assert_eq!(notdef_w, 0);
    let (glyph1_w, _) = hmtx.get(1).expect("glyph 1 metric");
    assert_eq!(glyph1_w, 1200);
}

#[test]
fn file_backed_apis_match_in_memory_and_fuse_transform() {
    let tmp = std::env::temp_dir().join(format!("maple-cjk-files-test-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&tmp);
    std::fs::create_dir_all(&tmp).expect("create temp dir");

    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let base_path = repo_root.join("sources/MapleMono-NF-Base.ttf");
    let vf_path = repo_root.join("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");

    let out_regular = tmp.join("regular.ttf");
    let out_bold = tmp.join("bold.ttf");
    let specs: Vec<InstanceSpec> = [400.0, 700.0]
        .into_iter()
        .map(|w| {
            let mut axes = BTreeMap::new();
            axes.insert("wght".into(), w);
            InstanceSpec {
                axes,
                remove_overlaps: true,
                ..InstanceSpec::default()
            }
        })
        .collect();
    instantiate_variable_font_batch_to_files(
        &vf_path,
        &specs,
        &[out_regular.clone(), out_bold.clone()],
    )
    .expect("batch to files");
    assert!(out_regular.is_file() && out_bold.is_file());

    let transform = CjkTransformConfig {
        match_width: 1200,
        target_width: 1000,
        scale_factor: (0.95, 0.95),
        ..CjkTransformConfig::default()
    };
    let fused_path = tmp.join("fused.ttf");
    let fused = merge_ttfonts_files(
        &base_path,
        &out_regular,
        true,
        Some(&transform),
        Some(&fused_path),
    )
    .expect("fused merge_ttfonts_files");
    assert!(fused.bytes.is_none());
    assert!(fused_path.is_file());

    let base_bytes = std::fs::read(&base_path).expect("read base");
    let extra_bytes = std::fs::read(&out_regular).expect("read extra");
    let seq_merged = merge_ttfonts(&base_bytes, &extra_bytes, true).expect("seq merge");
    let seq_bytes =
        change_glyph_width_or_scale(&seq_merged.bytes, &transform).expect("seq transform");
    let fused_bytes = std::fs::read(&fused_path).expect("read fused");
    assert_eq!(fused.added_glyphs, seq_merged.added_glyphs);
    assert_eq!(fused.added_codepoints, seq_merged.added_codepoints);
    assert_eq!(fused_bytes, seq_bytes);

    let vf_out = tmp.join("merged-vf.ttf");
    let vf_res = merge_vf_files(&vf_path, &vf_path, Some(&vf_out), true).expect("merge_vf_files");
    assert!(vf_res.bytes.is_none() && vf_out.is_file());

    let masters_out = tmp.join("merged-masters-vf.ttf");
    let masters_res = merge_masters_into_vf_files(
        &vf_path,
        &out_regular,
        &out_regular,
        &out_regular,
        "wght",
        Some(&masters_out),
    )
    .expect("merge_masters_into_vf_files");
    assert!(masters_res.bytes.is_none() && masters_out.is_file());

    let _ = std::fs::remove_dir_all(&tmp);
}

#[test]
fn instantiate_cff2_masters_to_glyf_preserves_multi_master_topology() {
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let cff2_path = repo_root.join("sources/cjk/variable-source/ResourceHanRoundedJP-VF.otf");
    if !cff2_path.is_file() {
        eprintln!(
            "skipping CFF2 multi-master test: {} not present",
            cff2_path.display()
        );
        return;
    }

    let tmp = std::env::temp_dir().join(format!("maple-cff2-masters-test-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&tmp);
    std::fs::create_dir_all(&tmp).expect("create temp dir");

    let master_axes: Vec<BTreeMap<String, f64>> = [300.0, 500.0, 900.0]
        .into_iter()
        .map(|w| {
            let mut m = BTreeMap::new();
            m.insert("wght".into(), w);
            m.insert("ROND".into(), 100.0);
            m
        })
        .collect();
    let out_paths: Vec<PathBuf> = ["100", "400", "800"]
        .into_iter()
        .map(|name| tmp.join(format!("{name}-master.ttf")))
        .collect();

    let raw = std::fs::read(&cff2_path).expect("read jp cff2");
    let mut stripped_font = Font::read(raw, ReadOptions::default()).expect("parse jp cff2");
    for tag in [
        b"BASE", b"GDEF", b"GPOS", b"GSUB", b"HVAR", b"MVAR", b"VORG", b"VVAR", b"vhea", b"vmtx",
    ] {
        stripped_font.remove(Tag::new(tag));
    }
    let stripped_path = tmp.join("jp-stripped.otf");
    let stripped_bytes = stripped_font
        .write(&fontoxide_ttlib::WriteOptions::default())
        .expect("write stripped jp cff2");
    std::fs::write(&stripped_path, stripped_bytes).expect("save stripped jp cff2");

    let transform = SourceMasterTransform {
        target_advance_width: 1200,
        x_scale: 1.03,
        y_scale: 1.05,
        x_shift: 100,
        y_shift: -25,
        convert_cff_to_glyf: false,
        zero_width_codepoints: Vec::new(),
    };
    instantiate_cff2_masters_to_glyf_files(
        &stripped_path,
        &master_axes,
        &out_paths,
        Some(1000),
        Some(&transform),
    )
    .expect("instantiate cff2 masters to glyf");

    for path in &out_paths {
        let bytes = std::fs::read(path).expect("read output master");
        let mut font = Font::read(bytes, ReadOptions::default()).expect("parse master");
        assert!(font.contains(Tag::new(b"glyf")));
        assert!(!font.contains(Tag::new(b"CFF2")));
        assert!(!font.contains(Tag::new(b"CFF ")));
        let hhea = font.get::<Hhea>().expect("hhea").expect("has hhea").clone();
        assert_eq!(hhea.advance_width_max, 1200);
    }

    let _ = std::fs::remove_dir_all(&tmp);
}
