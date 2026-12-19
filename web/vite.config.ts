import { execSync } from 'node:child_process'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// The speed switch (repo-root cadence_profiles.json, read by the jobs every tick) is baked into the site at build
// time, so Health's freshness limits follow the same word. Toggling the speed is a merge, and every merge rebuilds
// the site — the two cannot disagree. An unreadable file bakes in {} (every state reads "fast", the learned rhythm).
function readSpeedProfiles(): Record<string, unknown> {
  try {
    return JSON.parse(readFileSync(fileURLToPath(new URL('../cadence_profiles.json', import.meta.url)), 'utf-8'))
  } catch {
    return {}
  }
}
const speedProfiles = readSpeedProfiles()

// The legislator page's census files (tools/districts/export_web.py -> web/districts/<st>/<chamber>.json). Only THIS
// build's state is copied, served at /districts/<chamber>.json, so a state's site never carries another state's data
// however many states are built (Standard #6). A state with no folder ships none, and the page says so.
function stateDistricts(state: string): Plugin {
  const dir = fileURLToPath(new URL(`./districts/${state.toLowerCase()}/`, import.meta.url))
  const files = (): string[] => {
    try {
      return readdirSync(dir).filter((f) => f.endsWith('.json'))
    } catch {
      return []    // no folder for this state: nothing to copy (the page shows "not available for this state yet")
    }
  }
  return {
    name: 'state-districts',
    configureServer(server) {
      server.middlewares.use('/districts/', (req, res, next) => {
        const f = (req.url ?? '').replace(/^\//, '').split('?')[0]
        if (!files().includes(f)) return next()
        res.setHeader('content-type', 'application/json')
        res.end(readFileSync(dir + f))
      })
    },
    generateBundle() {
      for (const f of files()) this.emitFile({ type: 'asset', fileName: `districts/${f}`, source: readFileSync(dir + f) })
    },
  }
}

// A build stamp in index.html: which state this build is for and which commit it came from. The site probe
// (tools/verification/site_probe.py) reads it from the live page, so "the PA site is serving a VA build" and "the
// live site is days behind main" (a deploy that failed quietly) are checked, not assumed. Public by design: a state
// code and a commit id. Cloudflare Workers Builds sets WORKERS_CI_COMMIT_SHA; elsewhere git is asked; failing both,
// "unknown" (the probe then says the stamp is unreadable, never "current").
function buildStamp(state: string): Plugin {
  let commit = process.env.WORKERS_CI_COMMIT_SHA || ''
  if (!commit) {
    try {
      commit = execSync('git rev-parse HEAD', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()
    } catch {
      commit = 'unknown'   // not a git checkout: the probe reports the stamp as unreadable
    }
  }
  const stamp = JSON.stringify({ state: state.toUpperCase(), commit, built: new Date().toISOString().slice(0, 19) + 'Z' })
  return {
    name: 'build-stamp',
    transformIndexHtml: () => [{ tag: 'meta', attrs: { name: 'bt-build', content: stamp }, injectTo: 'head' }],
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // the same VITE_STATE the app reads (src/states/index.ts), from the environment or a .env file; unset = Virginia
  const state = String(process.env.VITE_STATE || loadEnv(mode, process.cwd(), 'VITE_').VITE_STATE || 'VA')
  return {
    plugins: [react(), stateDistricts(state), buildStamp(state)],
    define: { __SPEED_PROFILES__: JSON.stringify(speedProfiles) },
  }
})
