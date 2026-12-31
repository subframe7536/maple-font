import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { createServer, type ViteDevServer } from 'vite'

const WEBSITE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')

let server: ViteDevServer
let artifactSummary: typeof import('../../src/lib/artifact-summary.ts')
let acquisition: typeof import('../../src/lib/acquisition.ts')
let fontConfig: typeof import('../../src/lib/font-config.ts')
let fontDownloader: typeof import('../../src/lib/font-downloader.ts')
let releaseMatrix: typeof import('../../src/lib/release-matrix.ts')

before(async () => {
  server = await createServer({
    root: WEBSITE_ROOT,
    logLevel: 'error',
    server: { middlewareMode: true },
    appType: 'custom',
  })
  artifactSummary = (await server.ssrLoadModule('/src/lib/artifact-summary.ts')) as typeof artifactSummary
  acquisition = (await server.ssrLoadModule('/src/lib/acquisition.ts')) as typeof acquisition
  fontConfig = (await server.ssrLoadModule('/src/lib/font-config.ts')) as typeof fontConfig
  fontDownloader = (await server.ssrLoadModule('/src/lib/font-downloader.ts')) as typeof fontDownloader
  releaseMatrix = (await server.ssrLoadModule('/src/lib/release-matrix.ts')) as typeof releaseMatrix
})

after(async () => {
  await server?.close()
})

test('fontConfigQuery strips page-specific params like step and dialog', () => {
  const qs = fontConfig.fontConfigQuery(
    '?wd=slim&nf=default&s=16&lh=1.7&i=1&fmt=ttf&h=0&f=cv01,calt&target=desktop&step=get&dialog=build',
  )
  const params = new URLSearchParams(qs)
  assert.equal(params.get('step'), null)
  assert.equal(params.get('dialog'), null)
  assert.equal(params.get('wd'), 'slim')
  assert.equal(params.get('i'), '1')
  assert.equal(params.get('f'), 'calt,cv01')
})

test('playground -> choose -> playground round-trip preserves full config', () => {
  const base = fontConfig.getRecommendedConfig('zh-CN')
  const custom = {
    ...base,
    selection: {
      ...base.selection,
      width: 'slim' as const,
      cjk: 'cn' as const,
      nerdFont: 'default' as const,
      ligature: true,
    },
    extraFeatures: ['cv01', 'ss03'],
    preview: {
      weight: 500,
      fontSize: 16,
      lineHeight: 1.7,
      italic: true,
    },
    build: {
      format: 'ttf' as const,
      hinted: false,
      familyName: 'Maple Test',
      fontLineHeight: 1.15,
    },
  }

  const href = fontConfig.buildPlaygroundHrefWithConfig('/zh-cn/playground', custom, 'build')
  const [pathname, search = ''] = href.split('?')
  assert.equal(pathname, '/zh-cn/playground')
  assert.ok(search.includes('dialog=build'))

  const clean = fontConfig.fontConfigQuery(search)
  const parsed = fontConfig.parseFontConfigFromParams(
    new URLSearchParams(clean),
    fontConfig.getRecommendedConfig('en'),
  )
  assert.equal(parsed.selection.width, 'slim')
  assert.equal(parsed.selection.cjk, 'cn')
  assert.equal(parsed.preview.italic, true)
  assert.equal(parsed.preview.weight, 500)
  assert.equal(parsed.build.familyName, 'Maple Test')
  assert.equal(parsed.build.fontLineHeight, 1.15)
  assert.deepEqual(parsed.extraFeatures, ['cv01', 'ss03'])

  const reserialized = fontConfig.serializeFontConfigToParams(parsed)
  assert.equal(reserialized.get('name'), 'Maple Test')
  assert.equal(reserialized.get('flh'), '1.15')
})

test('preferred format restores VF when switching default -> slim -> default', () => {
  const initialPref = { format: 'variable' as const, hinted: false, nerdFont: 'default' as const }

  const onSlim = releaseMatrix.resolveEffectiveSelectionWithPreference(initialPref, {
    width: 'slim',
    cjk: 'none',
    nerdFont: 'default',
  })
  assert.equal(onSlim.format, 'ttf')

  const backToDefault = releaseMatrix.resolveEffectiveSelectionWithPreference(initialPref, {
    width: 'default',
    cjk: 'none',
    nerdFont: 'default',
  })
  assert.equal(backToDefault.format, 'variable')

  const updatedPref = { format: 'ttf' as const, hinted: false, nerdFont: 'default' as const }
  const staysTtf = releaseMatrix.resolveEffectiveSelectionWithPreference(updatedPref, {
    width: 'default',
    cjk: 'none',
    nerdFont: 'default',
  })
  assert.equal(staysTtf.format, 'ttf')
})

test('artifact summary persists when familyName or lineHeight is customized', () => {
  const config = {
    ...fontConfig.getRecommendedConfig('zh-CN'),
    selection: {
      style: 'default' as const,
      width: 'slim' as const,
      cjk: 'cn' as const,
      nerdFont: 'default' as const,
      ligature: true,
    },
    extraFeatures: ['cv01'],
    build: {
      format: 'ttf' as const,
      hinted: false,
      familyName: 'Maple Test',
      fontLineHeight: 1.15,
    },
  }
  const plan = acquisition.resolveAcquisitionPlan(config, 'v8.0')
  const summary = artifactSummary.buildArtifactSummary(config, plan)

  assert.equal(summary.familyName, 'Maple Test NF CN')
  assert.equal(summary.exactPrebuilt, false)
  assert.equal(summary.sizeKind, 'base')
  assert.ok(summary.sizeBytes !== null && summary.sizeBytes > 100 * 1024 * 1024)
  assert.equal(summary.isLargeDownload, true)
  assert.deepEqual(summary.modifiedFeatures, ['cv01'])
  assert.deepEqual(summary.advancedOverrides, ['familyName', 'fontLineHeight'])
})

test('resolveExportPrimaryAction guarantees one deterministic CTA per state', () => {
  assert.equal(
    artifactSummary.resolveExportPrimaryAction({
      mode: 'prebuilt',
      hasLocalFile: false,
      hasOverrides: false,
      hasExtraFeatures: false,
      building: false,
      hasError: false,
      hasArtifact: false,
    }).primary,
    'exact-download',
  )

  assert.equal(
    artifactSummary.resolveExportPrimaryAction({
      mode: 'app-config',
      hasLocalFile: false,
      hasOverrides: false,
      hasExtraFeatures: true,
      building: false,
      hasError: false,
      hasArtifact: false,
    }).primary,
    'build',
  )

  const errAction = artifactSummary.resolveExportPrimaryAction({
    mode: 'browser-build',
    hasLocalFile: false,
    hasOverrides: true,
    hasExtraFeatures: false,
    building: false,
    hasError: true,
    hasArtifact: false,
  })
  assert.equal(errAction.primary, 'retry')
  assert.equal(errAction.showManualDownload, true)
  assert.equal(errAction.showInlineDropzone, true)

  assert.equal(
    artifactSummary.resolveExportPrimaryAction({
      mode: 'browser-build',
      hasLocalFile: false,
      hasOverrides: true,
      hasExtraFeatures: false,
      building: false,
      hasError: false,
      hasArtifact: true,
    }).primary,
    'redownload',
  )
})

test('downloader helpers validate mirror templates and ZIP headers', () => {
  const target = 'https://github.com/subframe7536/maple-font/releases/download/v8.0/MapleMono-NF-VF.zip'
  assert.equal(
    fontDownloader.applyMirrorTemplate(target, 'https://proxy.example/{url}'),
    `https://proxy.example/${target}`,
  )
  const candidates = fontDownloader.buildMirrorCandidates(target, 'https://custom.example/{url}')
  assert.equal(candidates[0]?.label, 'custom.example')
  assert.equal(candidates.at(-1)?.label, 'github.com')

  assert.equal(fontDownloader.isZipBytes(new Uint8Array([0x50, 0x4b, 0x03, 0x04])), true)
  assert.equal(fontDownloader.isZipBytes(new Uint8Array([0x00, 0x01, 0x00, 0x00])), false)
})

test('resolveExactFamilyName matches default and custom naming rules', () => {
  assert.equal(
    releaseMatrix.resolveExactFamilyName({
      baseFamily: 'Maple Mono',
      style: 'default',
      ligature: true,
      width: 'slim',
      nerdFont: 'default',
      cjk: 'cn',
    }),
    'Maple Mono SL NF CN',
  )
  assert.equal(
    releaseMatrix.resolveExactFamilyName({
      baseFamily: 'Maple Test',
      style: 'normal',
      ligature: false,
      width: 'slim',
      nerdFont: 'default',
      cjk: 'cn',
    }),
    'Maple Test NF CN',
  )
})
