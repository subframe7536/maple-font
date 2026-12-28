#!/usr/bin/env node
/**
 * Fetch Maple Mono release asset metadata (tag, channel, published date, exact zip sizes)
 * from the GitHub API and write `website/src/data/release-assets.json`.
 *
 * Designed to run in CI (`.github/workflows/pages.yml`) with `GITHUB_TOKEN`.
 * If offline, rate-limited, or missing network access, preserves the existing snapshot.
 */

import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
const OUT_PATH = resolve(SCRIPT_DIR, '..', 'src', 'data', 'release-assets.json')
const REPO = process.env.GITHUB_REPOSITORY || 'subframe7536/maple-font'
const TOKEN = process.env.GITHUB_TOKEN || process.env.GH_TOKEN || ''
const REQUESTED_TAG = (process.env.RELEASE_TAG || process.env.VITE_MAPLE_RELEASE_TAG || '').trim()

interface Release {
  tag_name: string
  draft: boolean
  prerelease: boolean
  published_at: string | null
  html_url: string
  assets: { name: string; size: number }[]
}

function detectChannel(tag: string, prerelease: boolean) {
  if (prerelease || /-(alpha|beta|rc)/i.test(tag)) {
    return 'beta'
  }
  return 'stable'
}

function readExisting(): { tag?: string } | null {
  if (!existsSync(OUT_PATH)) {
    return null
  }
  try {
    return JSON.parse(readFileSync(OUT_PATH, 'utf-8'))
  } catch {
    return null
  }
}

async function fetchJson<T>(url: string): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/vnd.github+json',
    'User-Agent': 'maple-font-website-build',
    'X-GitHub-Api-Version': '2022-11-28',
  }
  if (TOKEN) {
    headers.Authorization = `Bearer ${TOKEN}`
  }
  const response = await fetch(url, { headers, signal: AbortSignal.timeout(15000) })
  if (!response.ok) {
    throw new Error(`GitHub API returned ${response.status} for ${url}`)
  }
  return response.json() as Promise<T>
}

async function resolveRelease(): Promise<Release> {
  const existing = readExisting()
  const targetTag = REQUESTED_TAG || existing?.tag || ''

  if (targetTag) {
    try {
      return await fetchJson<Release>(
        `https://api.github.com/repos/${REPO}/releases/tags/${encodeURIComponent(targetTag)}`,
      )
    } catch (error) {
      console.warn(`[release-assets] Tag lookup for ${targetTag} failed: ${String(error)}`)
    }
  }

  const releases = await fetchJson<Release[]>(`https://api.github.com/repos/${REPO}/releases?per_page=15`)
  if (!Array.isArray(releases)) {
    throw new Error('Unexpected response shape from GitHub releases list')
  }
  const candidate = releases.find(
    (rel) =>
      rel &&
      !rel.draft &&
      typeof rel.tag_name === 'string' &&
      /^v\d/.test(rel.tag_name) &&
      Array.isArray(rel.assets) &&
      rel.assets.length > 0,
  )
  if (!candidate) {
    throw new Error('No published font release with assets found')
  }
  return candidate
}

async function main() {
  const existing = readExisting()
  try {
    const release = await resolveRelease()
    const assets: Record<string, number> = {}
    for (const asset of release.assets || []) {
      if (
        asset &&
        typeof asset.name === 'string' &&
        asset.name.endsWith('.zip') &&
        typeof asset.size === 'number' &&
        asset.size > 0
      ) {
        assets[asset.name] = asset.size
      }
    }
    const sortedAssets = Object.fromEntries(
      Object.entries(assets).sort(([a], [b]) => a.localeCompare(b)),
    )
    const count = Object.keys(sortedAssets).length
    if (count === 0) {
      throw new Error(`Release ${release.tag_name} contained no .zip assets`)
    }
    const payload = {
      tag: release.tag_name,
      channel: detectChannel(release.tag_name, Boolean(release.prerelease)),
      publishedAt: release.published_at || null,
      htmlUrl: release.html_url || `https://github.com/${REPO}/releases`,
      fetchedAt: new Date().toISOString(),
      assets: sortedAssets,
    }
    writeFileSync(OUT_PATH, `${JSON.stringify(payload, null, 2)}\n`, 'utf-8')
    console.log(
      `[release-assets] Updated ${release.tag_name} (${payload.channel}) with ${count} archive sizes.`,
    )
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    console.warn(`[release-assets] Skipping update: ${message}`)
    if (!existing) {
      process.exitCode = 1
    }
  }
}

main()
