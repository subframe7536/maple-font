export interface InstallTab {
  id: string
  label: string
  command: string
  note?: string
}

export const INSTALL_TABS: readonly InstallTab[] = [
  {
    id: 'homebrew',
    label: 'Homebrew',
    command: 'brew install --cask font-maple-mono-nf',
    note: 'macOS & Linux',
  },
  {
    id: 'scoop',
    label: 'Scoop',
    command: 'scoop bucket add nerd-fonts\nscoop install Maple-Mono-NF',
    note: 'Windows',
  },
  {
    id: 'arch',
    label: 'Arch',
    command: 'paru -S ttf-maplemono-nf-unhinted',
    note: 'archlinuxcn',
  },
  {
    id: 'nix',
    label: 'Nix',
    command: 'fonts.packages = [ pkgs.maple-mono.NF-unhinted ];',
    note: 'Nixpkgs',
  },
  {
    id: 'cdn',
    label: 'CDN',
    command: 'npm install @fontsource/maple-mono',
    note: 'Fontsource / ZeoSeven Fonts',
  },
]

export interface PackageGuideRow {
  useCaseKey: 'pkgCoding' | 'pkgTerminal' | 'pkgCjk' | 'pkgWeb'
  choose: string
}

export const PACKAGE_GUIDE_ROWS: readonly PackageGuideRow[] = [
  { useCaseKey: 'pkgCoding', choose: 'TTF / OTF' },
  { useCaseKey: 'pkgTerminal', choose: 'NF / NFMono / NFPropo' },
  { useCaseKey: 'pkgCjk', choose: 'NF-CN / NF-TC / NF-JP / NF-KR' },
  { useCaseKey: 'pkgWeb', choose: 'WOFF2' },
]
