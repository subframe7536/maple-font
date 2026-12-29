//! Run one merge per process to measure peak RSS without including repeated file reads.
fn main() -> Result<(), Box<dyn std::error::Error>> {
    use std::{env, fs, time::Instant};

    let paths: Vec<_> = env::args_os().skip(1).collect();
    let [base, min, regular, max] = paths.as_slice() else {
        return Err("usage: bench_master_merge BASE_VF MIN REGULAR MAX".into());
    };
    let (base, min, regular, max) = (
        fs::read(base)?,
        fs::read(min)?,
        fs::read(regular)?,
        fs::read(max)?,
    );
    let start = Instant::now();
    let result = maple_font_core::cjk::merge_masters_into_vf(&base, &min, &regular, &max, "wght")?;
    println!(
        "{:.1} ms; {} glyphs and {} codepoints added; {} output bytes",
        start.elapsed().as_secs_f64() * 1000.0,
        result.added_glyphs.len(),
        result.added_codepoints,
        result.bytes.len()
    );
    Ok(())
}
