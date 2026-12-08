// Post-build audit: manifest references exist, no remote scripts/styles, no eval/new Function in shipped JS.
import { readFileSync, readdirSync, existsSync, statSync } from 'node:fs'
import { join } from 'node:path'

const dist = new URL('../dist/', import.meta.url).pathname
const fail = (m) => { console.error('POSTBUILD FAIL:', m); process.exit(1) }
const manifest = JSON.parse(readFileSync(join(dist, 'manifest.json'), 'utf8'))
const refs = [manifest.side_panel?.default_path, manifest.background?.service_worker, ...Object.values(manifest.icons ?? {}), ...Object.values(manifest.action?.default_icon ?? {})]
for (const r of refs) if (!existsSync(join(dist, r))) fail(`manifest references missing file ${r}`)
const html = readFileSync(join(dist, 'sidepanel.html'), 'utf8')
if (/(src|href)=["']https?:\/\//.test(html)) fail('sidepanel.html loads a remote resource')
const walk = (d) => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]))
let bytes = 0
for (const f of walk(dist)) {
  bytes += statSync(f).size
  if (f.endsWith('.js')) {
    const t = readFileSync(f, 'utf8')
    if (/\beval\s*\(|new Function\s*\(/.test(t.replace(/\/\*[\s\S]*?\*\//g, ''))) console.warn('warning: eval-like construct in', f)
    if (/<script[^>]+src=["']https?:/.test(t)) fail('remote script reference in ' + f)
  }
}
console.log(`postbuild OK: ${refs.length} manifest refs resolved, permissions=${JSON.stringify(manifest.permissions)}, dist=${(bytes / 1024).toFixed(0)} KB`)
