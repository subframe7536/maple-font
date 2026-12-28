import assert from 'node:assert/strict'
import { createServer } from 'vite'

// Load the same modules and JSON as the website, including Vite's import.meta.env.
const vite = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, appType: 'custom' })
try {
  const { getRecommendedConfig, parseFontConfigFromParams, serializeFontConfigToParams, fontConfigQuery } =
    await vite.ssrLoadModule('/src/lib/font-config.ts')
  const { resolveAcquisitionPlan } = await vite.ssrLoadModule('/src/lib/acquisition.ts')
  const { resolveExactFamilyName } = await vite.ssrLoadModule('/src/lib/release-matrix.ts')
  const { DEFAULT_WEIGHT_MAPPING, toBuildConfigJson, toBuildCliCommand } =
    await vite.ssrLoadModule('/src/lib/font-processor.ts')
  const read = (search) => parseFontConfigFromParams(new URLSearchParams(search), getRecommendedConfig('en'))
  const home = read('wd=slim&cjk=cn&nf=default&f=calt')
  assert.equal(resolveAcquisitionPlan(home).prebuilt.archiveName, 'MapleMonoSL-NF-CN-unhinted.zip')
  const edited = read('wd=slim&cjk=cn&nf=default&liga=0&f=zero')
  assert.deepEqual(read(serializeFontConfigToParams(edited)), edited)
  const chinese = getRecommendedConfig('zh-CN')
  assert.deepEqual(read(serializeFontConfigToParams(chinese)), chinese)
  const explicitDefaults = read('s=16&lh=1.7')
  assert.deepEqual(read(serializeFontConfigToParams(explicitDefaults)), explicitDefaults)
  assert.equal(resolveAcquisitionPlan(edited).mode, 'app-config')
  assert.equal(resolveAcquisitionPlan(edited, undefined, { hasAdvancedOverride: true }).mode, 'browser-build')
  assert.equal(fontConfigQuery('wd=slim&f=zero,calt&utm_source=x'), fontConfigQuery('f=calt,zero&wd=slim'))
  const plainCjk = read('cjk=jp&nf=none&fmt=ttf&f=zero&liga=0')
  assert.equal(resolveAcquisitionPlan(plainCjk).mode, 'cli-build')
  assert.equal(resolveExactFamilyName(plainCjk.selection), 'Maple Mono NL JP')
  const build = {
    ...plainCjk.selection, ...plainCjk.build, normalPreset: false, includeItalic: true,
    freezeFeatures: plainCjk.extraFeatures, lineHeight: 1, standardZero: false,
    legacyThinWeightClass: false, weightMapping: DEFAULT_WEIGHT_MAPPING,
  }
  const json = JSON.parse(toBuildConfigJson(build))
  assert.equal(json.ligature, false)
  assert.deepEqual(json.cjk.locales, { cn: false, jp: true, tc: false, kr: false, custom: [] })
  assert.deepEqual(json.formats, ['ttf'])
  assert.equal(json.nerd_font.enable, false)
  assert.match(toBuildCliCommand(build), /--no-nf\b/)
  assert.match(toBuildCliCommand({ ...build, nerdFont: 'default' }), /--nf\b/)
  assert.deepEqual(JSON.parse(toBuildConfigJson({ ...build, cjk: 'none', hinted: true })).formats, ['ttf-autohint'])
  assert.equal(resolveAcquisitionPlan(home, 'v0.0.0').prebuilt.sizeBytes, null)
} finally {
  await vite.close()
}
