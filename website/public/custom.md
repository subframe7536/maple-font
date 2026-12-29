# Maple Mono — Custom Selection & Build Guide (For AI Agents)

You are helping a user choose or build the best edition of **Maple Mono** (open-source variable rounded monospace font, SIL Open Font License 1.1).

Repository: <https://github.com/subframe7536/maple-font>
CLI reference: <https://font.subf.dev/documentation/cli.md>
Build options: <https://font.subf.dev/documentation/build-options.md>
Feature reference: <https://font.subf.dev/documentation/opentype-features.md>
Releases: <https://github.com/subframe7536/maple-font/releases>

## Step 1: Gather User Requirements

Before recommending a package or build command, ask the user briefly about:

1. **Primary usage**: Code editor (VS Code, Cursor, Zed, JetBrains, Neovim), terminal (Ghostty, Kitty, WezTerm, Alacritty, iTerm2), Markdown/docs, AI agent UI, or web embedding (`WOFF2`).
2. **Variable vs static**: Modern editors & browsers support variable fonts (`wght` 100–800). Legacy tools or terminals that cannot pick variable weights need static `TTF` / `OTF`.
3. **Style preference**:
   - **Default**: Maple Mono's signature rounded forms, smart ligatures, cursive italics, and expressive `@ $ & % Q`.
   - **Normal** (`--normal`): Prebuilt JetBrains Mono-inspired preset (normalizes `@ $ & % Q` and classic letters while keeping slashed zero).
4. **Width variant**:
   - **Default (`600u`)**: Comfortable reading and writing.
   - **Narrow (`550u`)**: Denser diffs and split terminals.
   - **Slim (`500u`)**: Wide tables and compact logs.
5. **Nerd Font icons**:
   - **NF (Default)**: Keeps `600u` advance width and original icon size for best consistency.
   - **NF-Mono**: Scales icons down to fit strictly inside a single `600u` cell (for legacy terminals).
   - **NF-Propo**: Proportional icon widths (`750u–961u`), great for UI labels/status bars, **breaks monospace font detection**.
6. **CJK alignment**: None (Latin only), `CN` (Simplified Chinese), `TC` (Traditional Chinese), `JP` (Japanese), or `KR` (Korean). All CJK editions lock glyphs to exact `1200u` (2:1 against Latin `600u`).

## Step 2: Recommend a Prebuilt Release (Fastest Path)

Match the user's answers to a prebuilt archive from GitHub Releases:

- **Latin only, modern editor** → `MapleMono-Variable` (or `MapleMono-TTF` / `MapleMono-OTF` for static)
- **Classic JetBrains-like shapes** → add `Normal` (`MapleMonoNormal-*`)
- **Terminal / Neovim / file tree icons** → `MapleMono-NF` (or `MapleMono-NF-Mono` for strict single-cell width)
- **Icons + CJK (2:1 aligned)** → `MapleMono-NF-CN`, `MapleMono-NF-TC`, `MapleMono-NF-JP`, or `MapleMono-NF-KR`
- **Websites / `@font-face`** → `MapleMono-WOFF2`

Common package managers:

- Homebrew (macOS / Linux): `brew install --cask font-maple-mono-nf` (or `font-maple-mono-nf-cn`)
- Scoop (Windows): `scoop bucket add nerd-fonts && scoop install Maple-Mono-NF`
- Arch Linux: `yay -S ttf-maple-mono-nf`
- Nix: `nix profile install nixpkgs#maple-mono.NF`

## Step 3: Custom Local Build (Optional)

If the user wants custom frozen OpenType features, ligature toggles, custom line height, or a tailored width/CJK mix:

```sh
git clone https://github.com/subframe7536/maple-font.git --depth 1 -b variable
cd maple-font
uv run build.py --help
```

Useful examples:

```sh
# Dry-run to preview outputs
uv run build.py --dry

# Build static TTF with Normal preset
uv run build.py --format ttf --normal

# Build with Nerd Font + Simplified Chinese
uv run build.py --format ttf --nf --cn

# Freeze specific OpenType features
uv run build.py --format ttf --feat zero,cv01,ss08
```

For full CLI flags and `config.json` options, consult:
<https://font.subf.dev/documentation/cli.md>
and <https://font.subf.dev/documentation/build-options.md>

## Commercial Use

Maple Mono is licensed under **SIL Open Font License 1.1**: free for personal and commercial use, bundling, and modification, provided the font files are not sold standalone.
