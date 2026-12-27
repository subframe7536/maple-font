#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const websiteDir = resolve(__dirname, '..')
const repoRoot = resolve(websiteDir, '..')
const outDir = resolve(websiteDir, 'src', 'wasm')
const wasmTarget = resolve(
  repoRoot,
  'target',
  'wasm32-unknown-unknown',
  'release',
  'maple_font_wasm.wasm',
)

function run(command, args, cwd = repoRoot) {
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

function hasCommand(command) {
  const result = spawnSync(command, ['--version'], { stdio: 'ignore' })
  return !result.error && result.status === 0
}

mkdirSync(outDir, { recursive: true })

console.log('[build:wasm] Compiling maple-font-wasm (wasm32-unknown-unknown --release)...')
run('cargo', [
  'build',
  '--release',
  '-p',
  'maple-font-wasm',
  '--target',
  'wasm32-unknown-unknown',
])

if (!existsSync(wasmTarget)) {
  throw new Error(`Expected wasm output not found: ${wasmTarget}`)
}

if (!hasCommand('wasm-bindgen')) {
  console.error(
    '[build:wasm] Missing wasm-bindgen CLI. Install matching version with:\n' +
      '  cargo install wasm-bindgen-cli --version 0.2.130',
  )
  process.exit(1)
}

console.log('[build:wasm] Generating JS/TS glue with wasm-bindgen...')
run('wasm-bindgen', [
  '--target',
  'web',
  '--out-dir',
  outDir,
  '--out-name',
  'maple_font_wasm',
  wasmTarget,
])

const generatedWasm = resolve(outDir, 'maple_font_wasm_bg.wasm')
if (hasCommand('wasm-opt')) {
  console.log('[build:wasm] Optimizing generated WASM with wasm-opt -Oz...')
  run('wasm-opt', ['-Oz', '--strip-debug', generatedWasm, '-o', generatedWasm])
} else {
  console.log('[build:wasm] wasm-opt not found; skipping post-optimization.')
}

console.log(`[build:wasm] Done -> ${outDir}`)
