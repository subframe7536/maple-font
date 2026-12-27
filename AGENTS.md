# AGENTS.md

## Purpose

Maple Mono is an open-source monospace font project. Keep changes small, deterministic, and scoped to the requested build, feature, CJK, or landing-page behavior.

## Working Rules

- Write code, comments, documentation, and commit messages in English. Reply to the repository owner in Chinese unless asked otherwise.
- Preserve unrelated user changes. Run `git status --short` before broad edits and inspect the final diff before finishing.
- Use `variable` as the default branch when reviewing branch differences.
- Do not add dependencies or change package managers without a clear need. Use `uv` for Python.
- Do not manually edit font binaries, UFO sources, or generated outputs when the repository provides a generator.
- Treat designspace and UFO sources as coupled inputs: every designspace change is accompanied by changes to the corresponding UFO sources.
- Avoid changing font names, versioning, release packaging, or output layout unless the request explicitly requires it.
- When adding or changing a `build.py` CLI flag, update the `build.py --help` reference in `documentation/cli.md` (English only) in the same change.

## Repository Map

- `build.py`: Public font-build CLI.
- `task.py`: Public task-runner CLI.
- `scripts/`: Python implementation package. Use `scripts.*` imports for cross-module imports.
  - `scripts/config/`: Build configuration and CLI parsing.
  - `scripts/pipeline/`: `main.py` orchestrates the build, `command.py` handles CLI and reporting, `paths.py` holds shared paths/source helpers, `output.py` defines the `Output` base class and base keys/inputs, `selection.py` selects outputs, `cache.py` tracks freshness, `compiler/` prepares sources (`sources.py`) and runs gftools (`gftools.py`), `format/` groups `Output` subclasses by shared inputs (`variable.py`, `ttf.py`, `otf.py`, `ttf_autohint.py`, `woff2.py`, `nerd_font/` and `cjk/`), and `finish.py` handles archives and QA.
  - `scripts/config/resolver.py`: Build configuration resolution.
  - `scripts/cjk/archive.py`: Published archive and digest helpers for CJK bases.
  - `scripts/utils/`: Filesystem, process, archive, download, errors, version, and on-demand native wheel loader (`native.py`) helpers.
  - `scripts/font_ops/`: Shared font and glyph operations, Designspace/UFO source preparation (`designspace.py`), transforms, and protocols (with optional `maple_font_native` dispatch for NF/CJK kernels).
  - `scripts/cjk/`: CJK models, configuration, outline conversion,
    variable-font operations, presets, and builder (with optional `maple_font_native` dispatch and pure-Python fallback).
  - `scripts/feature/`: Typed feature catalog, compiler, freeze logic, and feature application.
  - `scripts/task/`: Task-runner commands and release matrix (`matrix.py`).
  - `scripts/tests/`: Python unit tests.
- `crates/`: Rust workspace powered by `fontoxide`:
  - `crates/maple-font-core/`: Pure-Rust binary font patcher (`inspect_font`, `patch_font`) and feature-gated `cjk` acceleration kernels.
  - `crates/maple-font-wasm/`: Raw C ABI WebAssembly wrapper (no `wasm-bindgen`) with pure-Rust `woff` (WOFF2) support for the browser `/playground` (excludes `cjk`).
  - `crates/maple-font-py/`: PyO3 (`abi3-py313`) extension (`maple_font_native`, with `cjk`) published as rolling wheels to the fixed `build-font-wheel` Release tag.
  - `crates/README.md`: Rust workspace layout, features, and local checks.
- `website/`: SolidJS landing page and WASM `/playground` deployed to GitHub Pages (`--base=/maple-font/`) via `.github/workflows/pages.yml`.
- `scripts/pipeline/README.md`: How outputs are chosen, skipped and built, and how the cache decides.
- `scripts/README.md`: Global build-system architecture and ownership map.
- `scripts/maintenance.md`: Maintainer workflow for source updates, CJK bases, native wheels, website deployment, validation, and releases.
- `scripts/cjk/README.md`: CJK source, configuration, generation, and cache guide.
- `scripts/feature/README.md`: OpenType feature AST and generation guide.
- `sources/`: Font sources, CJK assets, schema, and generated `.fea` / `metadata.json` outputs in `sources/features/`.
- `config.json`: Default build configuration, validated by `sources/schema.json`.
- `fonts/`: Generated build artifacts; never edit manually.

## Setup and Commands

Use the smallest command that validates the change.

```sh
uv sync
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run python -m unittest discover -s scripts/tests
```

Rust workspace checks (when editing `crates/`):

```sh
cargo fmt --check -p maple-font-core
cargo check --workspace
cargo test -p maple-font-core --features woff,cjk
cargo check -p maple-font-wasm --target wasm32-unknown-unknown
```

Website checks (under `website/`, when editing `website/` or `crates/maple-font-wasm/`):

```sh
pnpm run typecheck
pnpm exec vite build --base=/maple-font/
```

Useful build commands:

```sh
uv run build.py --dry
uv run build.py --format ttf --debug
uv run build.py --format ttf --cn --debug
uv run task.py fea
```

The downloaded `FontPatcher/` tool are intentionally excluded from root Python Ruff and ty checks.

## Validation by Change Type

- **Python changes:** Run Ruff format check, Ruff lint, ty, and the unit suite. Apply formatting with `uv run ruff format <paths>` when needed; do not hand-format generated files.
- **FontTools type-adaptation changes:** Run `uv run ty check`; keep table-field types in `scripts/font_ops/fonttools.py` precise enough to expose invalid field names and values.
- **Feature changes under `scripts/feature/`:** Run `uv run task.py fea`, then inspect all generated changes before keeping them.
- **Build configuration or pipeline changes:** Start with `uv run build.py --dry`. Use `--debug`, `--format ttf`, and `--least-styles` before attempting a full build.
- **CJK changes:** Avoid full CJK builds unless required; they may download large source archives and take a long time.
- **Rust / native accelerator changes (`crates/`):** Run `cargo fmt --check`, `cargo check --workspace`, `cargo test -p maple-font-core --features woff,cjk`, and `cargo check -p maple-font-wasm --target wasm32-unknown-unknown`. When touching CFF/CFF2 patching, verify `TopDict.fd_select.gid_array` and `ots-sanitize` on the fixtures in `crates/maple-font-core/tests/fixtures/`.
- **Website / WASM changes (`website/`):** Run `pnpm run build:wasm` (when `crates/maple-font-wasm` or `crates/maple-font-core` changes), `pnpm run typecheck`, and verify both default `/` and subpath `pnpm exec vite build --base=/maple-font/` produce full prerendered HTML (handled via `website/scripts/prerender_server.mjs`).

## Safe Auto-fix Workflow

After a validation command reports fixable Python issues, use this order:

```sh
uv run ruff check . --fix
uv run ruff format .
uv run ruff format --check .
uv run ruff check .
uv run ty check
```

Ruff auto-fixes are limited to its default safe fixes. ty reports type diagnostics; do not apply automated type fixes or add diagnostic suppressions without reviewing the resulting diff and running the relevant unit tests or build validation.

## Generated Outputs

`uv run task.py fea` can update `sources/features/` (including `metadata.json`), `sources/MapleMono-*.ufo/features.fea`, `sources/schema.json`, `config.json`, `documentation/opentype-features.md`, and legacy `scripts/in_browser.py` (no longer used by `website/`). Keep these outputs synchronized when the feature source changes.

`website/src/wasm/` is generated locally by `pnpm run build:wasm` (gitignored) and bundled into `website/dist/client/` during deployment. `.github/workflows/native-wheels.yml` replaces assets in place under the fixed `build-font-wheel` GitHub release tag (rolling `manifest.json`, never marked as latest).

Treat `fonts/` as disposable build output. Do not commit generated churn unless it is necessary for the requested source change.

## Code Conventions

- Put imports at the top of the module. Import inside a function only for a development dependency (FontBakery, questionary).
- Avoid defining functions inside functions. Use a method, a module-level function or a small class.
- Give outputs and other families of behavior a base class (`Output`) instead of repeating the same shape in each module.
- Keep APIs focused and names explicit. Reuse nearby helpers such as `scripts/utils.py` instead of adding one-off wrappers.
- Keep import paths rooted at `scripts.*`; do not reintroduce the previous package namespace or filesystem paths.
- Keep output ordering stable to minimize generated diffs.
- Use structured parsing for JSON and font data. Add comments only for non-obvious font or build behavior.
- ty checks FontTools table fields through `scripts/font_ops/fonttools.py`. Add only verified fields and use narrow `Protocol` casts at the table boundary instead of suppressing diagnostics or casting to `Any`.

## Dependencies, Network, and Release Safety

- Python runtime dependencies belong in `pyproject.toml` and `requirements.txt`; Python development tools belong in the uv development dependency group.
- CN source downloads, Nerd Font assets, native accelerator wheel downloads (`build-font-wheel`, triggered only for NF/CJK builds; disable with `MAPLE_NO_NATIVE=1`), FontForge tooling, and release actions may require network access. Do not trigger them unless the task needs them.
- Never run release, publish, push, or destructive cleanup commands unless explicitly requested.

## Before Finishing

- Verify the changed files with `git diff --check`, `git diff --stat`, or `git status --short`.
- Run the smallest relevant validation commands and report anything skipped.
- Call out generated files and submodule changes explicitly.
