import type { CjkLocale, FontFormat, FontWidth } from '../data/features'

/**
 * Contract for client-side / worker-based Maple Mono font processing.
 *
 * The actual font binary pipeline is intentionally decoupled from the
 * `/playground` UI and will be implemented in a follow-up tracked by:
 * https://github.com/subframe7536/maple-font/issues/906
 */
export const FONT_PROCESSOR_ISSUE_URL = 'https://github.com/subframe7536/maple-font/issues/906'

export interface FontBuildOptions {
  /** Base family style preset. */
  normalPreset: boolean
  /** Width variant: Default (600u), Narrow (550u), or Slim (500u). */
  width: FontWidth
  /** Whether to freeze italic variants as well. */
  includeItalic: boolean
  /** Enable/disable OpenType ligatures (`calt`). */
  ligature: boolean
  /** OpenType feature tags to freeze (e.g. `['zero', 'cv01', 'ss08']`). */
  freezeFeatures: readonly string[]
  /** Target line-height multiplier (e.g. `1.0` to `1.8`). */
  lineHeight: number
  /** Output font container format. */
  format: FontFormat
  /** Optional CJK subset/merge target. */
  cjk: CjkLocale
  /** Optional Nerd Font icon patch mode. */
  nerdFont: 'none' | 'default' | 'mono' | 'propo'
}

export interface FontBuildProgress {
  stage: 'idle' | 'loading' | 'patching' | 'subsetting' | 'done' | 'error'
  percent: number
  message: string
}

export interface FontBuildArtifact {
  filename: string
  mimeType: string
  bytes: Uint8Array
}

export interface FontProcessorCapabilities {
  ready: boolean
  supportsFreeze: boolean
  supportsCjk: boolean
  supportsNerdFont: boolean
  trackingIssue: string
}

export interface FontProcessor {
  readonly capabilities: FontProcessorCapabilities
  build(
    options: FontBuildOptions,
    onProgress?: (progress: FontBuildProgress) => void,
    signal?: AbortSignal,
  ): Promise<FontBuildArtifact>
}

export class FontProcessorNotImplementedError extends Error {
  readonly trackingIssue: string

  constructor(message = 'In-browser font processing is not wired up yet.') {
    super(message)
    this.name = 'FontProcessorNotImplementedError'
    this.trackingIssue = FONT_PROCESSOR_ISSUE_URL
  }
}

/**
 * Default placeholder adapter used until issue #906 lands.
 * Swap this factory with the real worker/WASM adapter without changing UI code.
 */
export function createStubFontProcessor(): FontProcessor {
  return {
    capabilities: {
      ready: false,
      supportsFreeze: false,
      supportsCjk: false,
      supportsNerdFont: false,
      trackingIssue: FONT_PROCESSOR_ISSUE_URL,
    },
    async build(_options, onProgress) {
      onProgress?.({
        stage: 'error',
        percent: 0,
        message: `Font build pipeline pending (${FONT_PROCESSOR_ISSUE_URL})`,
      })
      throw new FontProcessorNotImplementedError()
    },
  }
}

/** Build a deterministic `config.json` snippet matching repository schema. */
export function toBuildConfigJson(options: FontBuildOptions): string {
  const featureFreeze: Record<string, 'enable' | 'disable'> = {}
  for (const id of options.freezeFeatures) {
    featureFreeze[id] = 'enable'
  }
  const config = {
    family_name: 'Maple Mono',
    normal: options.normalPreset,
    use_hinted: false,
    line_height: options.lineHeight,
    narrow: options.width === 'narrow',
    slim: options.width === 'slim',
    enable_liga: options.ligature,
    feature_freeze: featureFreeze,
    nerd_font: {
      enable: options.nerdFont !== 'none',
      mono: options.nerdFont === 'mono',
      propo: options.nerdFont === 'propo',
    },
    cn: {
      enable: options.cjk !== 'none',
      locale: options.cjk === 'none' ? undefined : options.cjk,
    },
  }
  return JSON.stringify(config, null, 2)
}

/** Build the equivalent `build.py` CLI command for local reproduction. */
export function toBuildCliCommand(options: FontBuildOptions): string {
  const args = ['uv run build.py', '--format', options.format]
  if (options.normalPreset) args.push('--normal')
  if (options.width === 'narrow') args.push('--narrow')
  if (options.width === 'slim') args.push('--slim')
  if (!options.ligature) args.push('--no-liga')
  if (options.freezeFeatures.length > 0) {
    args.push('--feat', options.freezeFeatures.join(','))
  }
  if (options.cjk !== 'none') {
    args.push(`--${options.cjk}`)
  }
  if (options.nerdFont === 'none') args.push('--no-nf')
  if (options.nerdFont === 'mono') args.push('--nf-mono')
  if (options.nerdFont === 'propo') args.push('--nf-propo')
  if (options.lineHeight !== 1.0) {
    args.push('--line-height', String(options.lineHeight))
  }
  return args.join(' ')
}
