# Maple Mono Maintenance Guide

This is the operational source of truth for maintainers. The other files under `scripts/` document implementation details; use this guide for source changes, generated files, CJK base refreshes, validation, and releases.

## Start safely

Work from a branch and inspect the worktree before changing anything:

```sh
git status --short
uv sync
```

The FontLab `.vfc` files, CJK preset JSON files, and feature source modules are inputs. Designspace/UFO sources, `.fea` files, release archives, and files under `fonts/` are generated outputs. Regenerate them with the task that owns them instead of editing them by hand. Exported root `sources/*.glyphs` files are local intermediates and are ignored.

Do not run a release, publish, or push command until the generated diff has been reviewed. `uv run task.py release ...` commits and pushes a version tag.

## Update the Maple Mono source

1. Edit the tracked regular or italic `.vfc` source in FontLab, then export the matching `sources/MapleMono[wght].glyphs` or `sources/MapleMono-Italic[wght].glyphs` file for each changed style. The exports are temporary inputs for conversion and must not be committed.
2. Regenerate the committed Designspace and UFO sources:

   ```sh
   uv run task.py designspace
   ```

   The generator measures `H` in each master to set the UFO italic angle and caret
   slope. It also sets the Designspace style maps that link Regular, Italic, Bold
   and Bold Italic. Other weights form separate upright and italic pairs.

   `tag_*` ligature glyphs and `.bg` variants are normalized to integer coordinates
   during conversion. Their 400-weight master is derived from the Thin and ExtraBold
   endpoints, so edit those endpoint masters rather than the middle layer. Review the
   complete diff under `sources/*.designspace` and `sources/*.ufo/`. If conversion
   reports compatibility errors, inspect `fonts/source-issues.json` before continuing.

3. If feature definitions or feature configuration changed in scripts/feature, regenerate all derived feature data:

   ```sh
   uv run task.py fea
   ```

   Review every generated file listed below. Do not keep unrelated churn.

4. Run a focused build before committing source changes:

   ```sh
   uv run build.py --format ttf --debug
   ```

   Add `--cjk cn` only when the change needs a CJK merge, and run `uv run build.py --googlefonts --qa` when verifying Google Fonts readiness. Stage cache identities track UFO/Designspace inputs, `.fea` files, transform modules, tool versions, and CJK/NF base assets; use `--dry` first when checking resolved inputs.

Feature generation updates these tracked outputs:

- `sources/features/regular.fea`
- `sources/features/italic.fea`
- `sources/features/cn.fea`
- `sources/features/regular_cn.fea`
- `sources/features/italic_cn.fea`
- `sources/features/metadata.json`
- `sources/MapleMono-*.ufo/features.fea` (when `--output` is the default `sources/features`, written without the banner; also written by `uv run task.py designspace` from the same generator)
- `documentation/opentype-features.md`
- `sources/schema.json` and the feature-freeze section in `config.json`
- The moving-rule list in legacy `scripts/in_browser.py` (no longer used by `website/`)

When deliberately adopting a new Nerd Font upstream release, build a base TTF first and run `uv run task.py nf`. The task checks the upstream release, updates `nerd_font.version` in `config.json`, downloads the matching patcher, and writes the three tracked NF base fonts under `sources/`. Use `uv run task.py nf --no-update` when the configured version is already correct and only the local NF outputs need rebuilding.

## Update CJK base fonts

The four source URLs are maintained manually. Update the `source.download.url` value in the relevant preset before starting a build:

| Locale | Preset                         |
| ------ | ------------------------------ |
| CN     | `sources/cjk/cn/config-cn.json` |
| TC     | `sources/cjk/tc/config-tc.json` |
| JP     | `sources/cjk/jp/config-jp.json` |
| KR     | `sources/cjk/kr/config-kr.json` |

Keep the URL pinned to the intended upstream release or ref. The committed static and variable hashes are the source of truth for the generated archive contents; CI does not look up a latest release or store a separate manifest.

### Published update (recommended)

1. Update `source.download.url` and `source.download.sha256` in the relevant preset. Hash the upstream font bytes after extraction (for JP, the OTF inside the 7z); this is separate from the generated static and variable base hashes. Update both TC and KR when their shared upstream changes. Then run `uv run task.py cjk --preset <locale>` locally. Review the generated fonts, then commit the config and matching `sources/cjk/<locale>/static-<locale>.sha256` and `variable-<locale>.sha256` files together.
2. Pushing one or more static or variable hash files triggers **Update CJK Base Fonts**. The workflow rebuilds the selected locales and validates both ZIPs, including root-level members, variable `fvar` tables, ZIP integrity, and the corresponding committed hash.
3. For a rebuild without a hash change, run the workflow manually and choose `all`, `cn`, `tc`, `jp`, or `kr`. Use `all` when bootstrapping a missing release or repairing an incomplete release; the workflow refuses to leave the release with fewer than eight locale/kind assets.
4. The workflow deletes and replaces both static and variable archives for only the changed locales. After upload it downloads the published ZIPs again and repeats the eight-asset validation.

The main release workflow downloads all eight `cjk-base` ZIPs and validates them against the committed hashes before building the normal release. A stale, missing, or corrupt CJK archive blocks the normal release; ordinary `build.py` and `task.py publish build` runs use local CJK directories and ZIPs first, then remote archives or source rebuilds.

### Local check or rebuild

Use the standalone task for a focused local build or when debugging a preset:

```sh
uv run task.py cjk --help
uv run task.py cjk --preset cn
```

The task rebuilds the regular and italic variable bases, writes their standalone variable ZIP/hash, and writes the static instances unless `--vf-only` is selected. Generated CJK fonts, temporary source files, and ZIPs under `sources/cjk/` are disposable; the tracked `static-<locale>.sha256` and `variable-<locale>.sha256` files are updated by the local task and committed with the matching config, so do not hand-edit either digest. Avoid a full CJK build unless the source URL, outline conversion, or generated base artifacts are part of the requested change.

## Create a Maple Mono release

### Prepare and tag locally

1. Finish source, feature, and CJK updates, then run the validation baseline below. Make sure the `cjk-base` release is current and its 8 hashes match the repository.
2. Preview the next version without changing files. The release task uses the development-only `questionary` menu with arrow-key navigation; each option includes its target tag and embedded font version, and `minor` is selected by default:

   ```sh
   uv run task.py release --dry
   ```

3. When the preview is correct, run the release task and confirm the prompt:

   ```sh
   uv run task.py release
   ```

   Choose `minor`, `major`, `pre-minor`, or `pre-major`. The task updates the PEP 440 project version in `pyproject.toml`, synchronizes the three-digit embedded version in `config.json` and all six UFO masters referenced by the two Designspaces in [`sources/config.yaml`](../sources/config.yaml), builds the release inputs, regenerates Fontsource and default, Narrow, and Slim variable WOFF2 assets under `woff2/variable/`, exports `requirements.txt`, copies CN assets, commits the intended release files, pushes the commit, and pushes the new tag.

   The Designspace files only point to the UFOs. The version lives in each UFO’s `fontinfo.plist` (`versionMajor` and `versionMinor`). These files are included in the release commit before the tag is created. For example, the next beta after `v8.0-beta.4` uses tag `v8.0-beta.5` and embedded version `Version 8.005`.

The embedded version uses two minor digits and one revision digit: `8.9` starts at `8.090` and `8.10` at `8.100`. Each beta and its final release advance the revision. Revision 9 is reserved for finalization. The release menu omits unavailable bumps; after minor 99, start a new major version.

### Build and publish GitHub release assets

The `Build All Formats and Release` workflow starts from a `v*` tag and runs the current single-matrix layout. The older split build workflow is not supported. It builds 12 profile/width bundles in parallel; each builds base outputs and all four CJK locales on the same runner. Default-width bundles produce 22 archives each; Narrow and Slim bundles produce 11 each. The final manifest still contains 176 archives, and the workflow creates a draft GitHub release with `uv run task.py publish release`.

For a manual rerun, use **Run workflow**. There is no tag input: it selects the latest `v*` tag by Git version sort. The workflow checks the tag against the project version, pins its commit for the matrix and draft release, and checks the remote tag again before creating the draft.

Before handing off a release, verify the draft contains the generated release manifest and all base, Nerd Font, and locale archives. If an asset is missing, fix the matrix/build input in `scripts/task/matrix.py` and rerun the workflow rather than uploading an ad-hoc archive.

## Native accelerator wheels and website deployment

- **Native wheels (`build-font-wheel`)**: Pushing changes under `crates/maple-font-core/**`, `crates/maple-font-py/**`, `Cargo.toml`, `Cargo.lock`, or `.github/workflows/native-wheels.yml` on `variable` triggers **Build Native Accelerator Wheels**. It builds six `abi3-py313` wheels and replaces assets in place under the fixed `build-font-wheel` GitHub release tag (with a rolling `manifest.json`, never marked as latest). Local builds download the matching wheel on demand only for NF/CJK outputs (`MAPLE_NO_NATIVE=1` disables it and falls back to pure Python).
- **Website & WASM (`/playground`)**: Pushing changes under `website/`, `crates/maple-font-core/`, `crates/maple-font-wasm/`, `sources/features/`, or `woff2/variable/` on `variable` triggers **Deploy Website to GitHub Pages**. It compiles `maple-font-wasm` with `wasm-opt -Oz` into `website/src/wasm/` (gitignored), builds font subsets (`website/scripts/build_fonts.py`), and runs `pnpm exec vite build --base=/maple-font/` with `website/scripts/prerender-server.ts` handling subpath SSR prerendering.

### Website scripts

Run commands from `website/` with Node.js 24 and pnpm. The TypeScript entry points in `scripts/` run directly under Node. `pnpm run typecheck` covers these scripts as well as the application.

- `pnpm run build:fonts` runs `scripts/build_fonts.py` through uv. Missing CJK variable pairs are restored from local archives or downloaded and verified. The `GITHUB` environment variable takes precedence over `github_mirror` in the repository's `config.json`.
- `pnpm run build:wasm` runs `scripts/build-wasm.ts`. `pnpm run fetch:releases` runs `scripts/fetch-release-assets.ts` to refresh the release snapshot.
- Vite loads `scripts/repo-assets.ts` for the license, social preview and sitemap. `scripts/prerender-server.ts` adapts requests to the deployment base after the SSR bundle is built.
- After building fonts, run `node scripts/render.ts header.html` for the header or omit the filename for all showcase images. Set `CHROME_PATH` to the Chrome or Chromium executable if needed. The renderer writes HTML under `scripts/image-gen/` and images under `../resources/`. Edit `scripts/render.ts` and `scripts/image-gen/shared.css` to change the artwork.

## Validation baseline

Run the smallest checks that cover the change, and run the full baseline before a release:

```sh
uv run build.py --dry
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run python -m unittest discover -s scripts/tests
```

For build pipeline changes and before releases, also run the end-to-end tests.
These compile real fonts and exercise cache reuse in isolated workspaces:

```sh
uv run python -m unittest discover -s scripts/tests_e2e
```

For CJK-only changes, add the focused suite before downloading large sources:

```sh
uv run python -m unittest \
  scripts.tests.test_cjk_assets \
  scripts.tests.test_cjk_base_order \
  scripts.tests.test_cjk_features
```

After any task, inspect `git diff --check`, `git diff --stat`, and `git status --short`. Generated outputs are part of the change only when the task intentionally updates their source of truth.
