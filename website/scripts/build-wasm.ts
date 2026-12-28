#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, rmSync, statSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const websiteDir = resolve(__dirname, '..')
const repoRoot = resolve(websiteDir, '..')
const outDir = resolve(websiteDir, 'src', 'wasm')
const profile = 'wasm-release'
const wasmTarget = resolve(
  repoRoot,
  'target',
  'wasm32-unknown-unknown',
  profile,
  'maple_font_wasm.wasm',
)

// Explicit feature flags are needed because `[profile.wasm-release]` sets
// `strip = true`, removing the `target_features` custom section that wasm-opt reads.
const WASM_OPT_FLAGS = [
  '-Oz',
  '--strip-debug',
  '--enable-bulk-memory',
  '--enable-nontrapping-float-to-int',
  '--enable-sign-ext',
  '--enable-mutable-globals',
  '--enable-multivalue',
  '--enable-reference-types',
]

const BUILDS = [
  {
    label: 'core (TTF/OTF/VF)',
    featuresArgs: ['--no-default-features'],
    outFile: resolve(outDir, 'maple_font_wasm.wasm'),
  },
  {
    label: 'woff2 (TTF/OTF/VF + WOFF2)',
    featuresArgs: ['--features', 'woff'],
    outFile: resolve(outDir, 'maple_font_wasm_woff2.wasm'),
  },
]

function run(command: string, args: string[], cwd = repoRoot): void {
  const result = spawnSync(command, args, {
    cwd,
    stdio: 'inherit',
  })
  if (result.error) {
    throw new Error(`Failed to run ${command}: ${result.error.message}`)
  }
  if (result.status !== 0) {
    process.exit(result.status ?? 1)
  }
}

function hasCommand(command: string): boolean {
  const result = spawnSync(command, ['--version'], { stdio: 'ignore' })
  return !result.error && result.status === 0
}

function formatMiB(filePath: string): string {
  return `${(statSync(filePath).size / 1024 / 1024).toFixed(2)} MiB`
}

mkdirSync(outDir, { recursive: true })

for (const stale of ['maple_font_wasm.js', 'maple_font_wasm.d.ts', 'maple_font_wasm_bg.wasm']) {
  rmSync(resolve(outDir, stale), { force: true })
}

const hasWasmOpt = hasCommand('wasm-opt')
if (!hasWasmOpt) {
  console.log('[build:wasm] wasm-opt not found; skipping post-optimization.')
}

for (const spec of BUILDS) {
  console.log(`[build:wasm] Compiling ${spec.label} (--profile ${profile})...`)
  run('cargo', [
    'build',
    '--profile',
    profile,
    '-p',
    'maple-font-wasm',
    '--target',
    'wasm32-unknown-unknown',
    ...spec.featuresArgs,
  ])

  if (!existsSync(wasmTarget)) {
    throw new Error(`Expected wasm output not found: ${wasmTarget}`)
  }

  copyFileSync(wasmTarget, spec.outFile)

  if (hasWasmOpt) {
    console.log(`[build:wasm] Optimizing ${spec.label} with wasm-opt -Oz --strip-debug...`)
    run('wasm-opt', [...WASM_OPT_FLAGS, spec.outFile, '-o', spec.outFile])
  }

  console.log(`[build:wasm] Built ${spec.outFile} (${formatMiB(spec.outFile)})`)
}
