#![cfg(feature = "cjk")]

use std::collections::BTreeMap;
use std::path::PathBuf;

use fontoxide_ttlib::ot::types::{VarRegionList, VarStore};
use fontoxide_ttlib::tables::glyf::{ComponentPlacement, GlyphComponent, Number};
use fontoxide_ttlib::tables::{Cff2, Cmap, Fvar, Glyf, Gvar, Head, Hhea, Hmtx, Maxp, Os2};
use fontoxide_ttlib::{Font, ReadOptions, Tag};
use maple_font_core::cjk::{
    CjkTransformConfig, InstanceSpec, SourceMasterTransform, change_glyph_width_or_scale,
    convert_cff_fonts_to_glyf, instantiate_cff2_masters_to_glyf_files, instantiate_variable_font,
    instantiate_variable_font_batch, instantiate_variable_font_batch_to_files,
    merge_masters_into_vf, merge_masters_into_vf_files, merge_ttfonts, merge_ttfonts_files,
    merge_vf, merge_vf_files,
};

fn scratch(name: &str) -> PathBuf {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../fonts/.cache/tests")
        .join(format!("{name}-{}", std::process::id()));
    std::fs::create_dir_all(&path).expect("create test directory");
    path
}

fn read_fixture(rel: &str) -> Vec<u8> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .join(rel);
    std::fs::read(&path).unwrap_or_else(|e| panic!("failed to read {rel}: {e}"))
}

#[test]
fn source_transform_rejects_partial_instances() {
    let bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let spec = InstanceSpec {
        make_static: false,
        transform: Some(SourceMasterTransform {
            x_scale: 2.,
            ..Default::default()
        }),
        ..Default::default()
    };
    let err = instantiate_variable_font(&bytes, &spec).unwrap_err();
    assert!(err.to_string().contains("fully instantiated"), "{err}");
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
    let tmp = scratch("maple-cjk-files-test");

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
#[ignore = "requires external ResourceHanRoundedJP-VF.otf"]
fn instantiate_cff2_masters_to_glyf_preserves_multi_master_topology() {
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let cff2_path = repo_root.join("sources/cjk/variable-source/ResourceHanRoundedJP-VF.otf");
    let tmp = scratch("maple-cff2-masters-test");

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

#[test]
fn small_cff2_masters_produce_truetype_files() {
    let dir = scratch("small-cff2");
    let mut input = Font::read(
        read_fixture("crates/maple-font-core/tests/fixtures/cff2_simple.otf"),
        Default::default(),
    )
    .unwrap();
    // Add a neutral axis to exercise the multi-master writer without external fonts.
    let mut axis = fontoxide_ttlib::tables::fvar::Axis::new(Tag::new(b"wght"));
    axis.min_value = 100.;
    axis.default_value = 400.;
    axis.max_value = 800.;
    input.insert(Box::new(Fvar {
        axes: vec![axis],
        ..Default::default()
    }));
    let top = &mut input.require::<Cff2>().unwrap().cff.top_dicts[0];
    top.var_store = Some(Box::new(VarStore {
        format: 1,
        var_region_list: Some(Box::new(VarRegionList {
            region_axis_count: Some(1),
            ..Default::default()
        })),
        ..Default::default()
    }));
    let path = dir.join("input.otf");
    std::fs::write(&path, input.write(&Default::default()).unwrap()).unwrap();
    let axes = [100., 400., 800.].map(|w| BTreeMap::from([("wght".into(), w)]));
    let outputs = ["a.ttf", "b.ttf", "c.ttf"].map(|name| dir.join(name));
    instantiate_cff2_masters_to_glyf_files(&path, &axes, &outputs, None, None).unwrap();
    for p in outputs {
        let bytes = std::fs::read(p).unwrap();
        assert_eq!(&bytes[..4], b"\0\x01\0\0");
        let mut font = Font::read(bytes, Default::default()).unwrap();
        assert!(font.has::<Glyf>());
        assert_eq!(font.require::<Maxp>().unwrap().v1.max_zones, 2);
        assert!(!font.has::<Fvar>());
    }
}

#[test]
fn reject_duplicate_destinations_before_io() {
    let dir = scratch("duplicate");
    let output = dir.join("duplicate.ttf");
    let sub = dir.join("sub");
    std::fs::create_dir_all(&sub).unwrap();
    #[cfg(unix)]
    std::os::unix::fs::symlink("..", sub.join("link")).unwrap();
    for alias in [
        #[cfg(unix)]
        sub.join("link/duplicate.ttf"),
        output.clone(),
        sub.join("../duplicate.ttf"),
        dir.join("missing/../duplicate.ttf"),
    ] {
        let paths = [output.clone(), alias];
        let missing = dir.join("missing.ttf");
        let specs = [InstanceSpec::default(), InstanceSpec::default()];
        let axes = [BTreeMap::new(), BTreeMap::new()];
        for result in [
            instantiate_variable_font_batch_to_files(&missing, &specs, &paths),
            instantiate_cff2_masters_to_glyf_files(&missing, &axes, &paths, None, None),
        ] {
            assert!(
                result
                    .unwrap_err()
                    .to_string()
                    .contains("duplicate output path")
            );
        }
        assert!(!output.exists());
    }
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn reject_variable_width_transform_and_missing_endpoint_glyph() {
    let vf = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    assert!(change_glyph_width_or_scale(&vf, &CjkTransformConfig::default()).is_err());
    let nf = read_fixture("sources/MapleMono-NF-Base.ttf");
    let mut min = Font::read(nf.clone(), Default::default()).unwrap();
    let gid = min.glyph_id("uF1AF0").unwrap();
    for table in &mut min.require::<Cmap>().unwrap().tables {
        table.cmap_mut().retain(|_, id| *id != gid);
    }
    let bytes = min.write(&Default::default()).unwrap();
    let err = merge_masters_into_vf(&vf, &bytes, &nf, &nf, "wght").unwrap_err();
    assert!(
        err.to_string().contains("Min master missing glyph uF1AF0"),
        "{err}"
    );
}

#[test]
fn merge_reuses_equal_endpoints_and_rejects_incompatible_contours() {
    let vf = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let nf = read_fixture("sources/MapleMono-NF-Base.ttf");
    let mut endpoint = Font::read(nf.as_slice(), ReadOptions::default()).unwrap();
    let gid = endpoint.glyph_id("uF1AF0").unwrap();
    let hmtx = endpoint.require::<Hmtx>().unwrap();
    let (width, lsb) = hmtx.get(gid).unwrap();
    hmtx.set(gid, (width + 20, lsb));
    let bytes = endpoint.write(&Default::default()).unwrap();
    let result = merge_masters_into_vf(&vf, &bytes, &nf, &bytes, "wght").unwrap();
    let mut merged = Font::read(result.bytes, ReadOptions::default()).unwrap();
    let dest = merged.glyph_id("uF1AF0").unwrap();
    assert_eq!(
        merged.require::<Gvar>().unwrap().get(dest).unwrap().len(),
        2
    );

    let glyph = endpoint
        .require::<Glyf>()
        .unwrap()
        .glyphs
        .get_mut(&gid)
        .unwrap();
    glyph.flags[0] ^= 1;
    glyph.data = None;
    let incompatible = endpoint.write(&Default::default()).unwrap();
    let err = merge_masters_into_vf(&vf, &nf, &nf, &incompatible, "wght").unwrap_err();
    assert!(
        err.to_string()
            .contains("Max master has incompatible topology for uF1AF0"),
        "{err}"
    );
}

#[test]
fn reject_mismatched_component_offset_scaling() {
    let vf = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let nf = read_fixture("sources/MapleMono-NF-Base.ttf");
    let mut master = Font::read(nf, ReadOptions::default()).unwrap();
    let gid = master.glyph_id("uF1AF0").unwrap();
    let mut variants = Vec::new();
    for flags in [0x0800, 0x1000] {
        let glyph = master
            .require::<Glyf>()
            .unwrap()
            .glyphs
            .get_mut(&gid)
            .unwrap();
        *glyph = Default::default();
        glyph.number_of_contours = -1;
        glyph.components.push(GlyphComponent {
            glyph: 1,
            flags,
            placement: ComponentPlacement::Offset {
                x: Number::Int(100),
                y: Number::Int(0),
            },
            transform: Some([[0.5, 0.], [0., 0.5]]),
        });
        variants.push(master.write(&Default::default()).unwrap());
    }
    let result = merge_masters_into_vf(&vf, &variants[0], &variants[1], &variants[1], "wght");
    assert!(
        matches!(result,Err(err) if err.to_string().contains("Min master has incompatible topology for uF1AF0"))
    );
}
#[test]
fn source_transform_applies_translation_after_component_scale() {
    let bytes = read_fixture("sources/cjk/variable-source/MapleMono-CJK-Base-VF.ttf");
    let mut font = Font::read(bytes, Default::default()).unwrap();
    font.require::<Gvar>().unwrap().set(2, Vec::new());
    let glyph = font.require::<Glyf>().unwrap().glyphs.get_mut(&2).unwrap();
    *glyph = Default::default();
    glyph.number_of_contours = -1;
    glyph.components.push(GlyphComponent {
        glyph: 1,
        flags: 0x1000,
        placement: ComponentPlacement::Offset {
            x: Number::Int(100),
            y: Number::Int(0),
        },
        transform: Some([[0.5, 0.], [0., 1.]]),
    });
    let bytes = font.write(&Default::default()).unwrap();
    let left = |x_shift| {
        let spec = InstanceSpec {
            axes: BTreeMap::from([("wght".into(), 400.)]),
            transform: Some(SourceMasterTransform {
                x_shift,
                ..Default::default()
            }),
            ..Default::default()
        };
        let instance = instantiate_variable_font(&bytes, &spec).unwrap();
        let mut out = Font::read(instance, Default::default()).unwrap();
        out.require::<Glyf>().unwrap().glyphs[&2].x_min
    };
    assert_eq!(left(100) - left(0), 100);
}

#[test]
fn merge_beyond_format_zero_creates_format_12() {
    for cp in [0x42, 0x4E00] {
        check_format_zero_fallback(cp);
    }
}

fn check_format_zero_fallback(cp: u32) {
    let mut base = Font::read(
        read_fixture("sources/MapleMono-NF-Base.ttf"),
        Default::default(),
    )
    .unwrap();
    let mut extra = Font::read(
        read_fixture("sources/MapleMono-NF-Base.ttf"),
        Default::default(),
    )
    .unwrap();
    let mut base_cmap = fontoxide_ttlib::tables::CmapSubtable::new(0);
    base_cmap.platform_id = 0;
    base_cmap.plat_enc_id = 0;
    base_cmap.language = Some(0);
    base_cmap.cmap_mut().insert(0x41, 1);
    base.insert(Box::new(fontoxide_ttlib::tables::Cmap {
        table_version: 0,
        tables: vec![base_cmap],
    }));

    let mut extra_cmap = fontoxide_ttlib::tables::CmapSubtable::new(4);
    extra_cmap.platform_id = 3;
    extra_cmap.plat_enc_id = 1;
    extra_cmap.language = Some(0);
    extra_cmap.cmap_mut().insert(cp, 1);
    extra.insert(Box::new(fontoxide_ttlib::tables::Cmap {
        table_version: 0,
        tables: vec![extra_cmap],
    }));
    let mut names = extra.glyph_order().unwrap().names().to_vec();
    names[1] = "uni4E00".into();
    extra.set_glyph_order(names);

    let merged = maple_font_core::cjk::merge_ttfonts(
        &base.write(&Default::default()).unwrap(),
        &extra.write(&Default::default()).unwrap(),
        false,
    )
    .unwrap();
    let mut out = Font::read(merged.bytes, Default::default()).unwrap();
    let cmap = out.require::<fontoxide_ttlib::tables::Cmap>().unwrap();
    assert!(cmap.tables.iter().any(|t| t.format == 12));
    assert!(
        cmap.tables
            .iter()
            .any(|t| t.format == 12 && t.cmap.get(&cp).is_some_and(|&gid| gid > 255))
    );
}
