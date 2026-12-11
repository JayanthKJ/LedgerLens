import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const localesDir = path.resolve(__dirname, '../src/i18n/locales')
const localeFiles = ['en.json', 'kn.json', 'hi.json']

function flatten(obj, prefix = '') {
  const keys = {}
  for (const [k, v] of Object.entries(obj)) {
    const keyPath = prefix ? `${prefix}.${k}` : k
    if (v !== null && typeof v === 'object' && !Array.isArray(v)) {
      Object.assign(keys, flatten(v, keyPath))
    } else {
      keys[keyPath] = v
    }
  }
  return keys
}

const maps = {}
for (const file of localeFiles) {
  const raw = fs.readFileSync(path.join(localesDir, file), 'utf8')
  const parsed = JSON.parse(raw)
  maps[file] = flatten(parsed)
}

const baseKeys = Object.keys(maps['en.json']).sort()
let hasError = false

for (const file of localeFiles) {
  const currentKeys = Object.keys(maps[file]).sort()
  const missing = baseKeys.filter((k) => !(k in maps[file]))
  const extra = currentKeys.filter((k) => !(k in maps['en.json']))
  const empty = currentKeys.filter(
    (k) => typeof maps[file][k] !== 'string' || maps[file][k].trim().length === 0,
  )

  if (missing.length > 0 || extra.length > 0 || empty.length > 0) {
    hasError = true
    console.error(`[i18n check failed] ${file}:`)
    if (missing.length) console.error('  Missing keys:', missing.join(', '))
    if (extra.length) console.error('  Extra keys:', extra.join(', '))
    if (empty.length) console.error('  Empty strings:', empty.join(', '))
  } else {
    console.log(`[i18n ok] ${file}: ${currentKeys.length} keys`)
  }
}

if (hasError) {
  process.exit(1)
}

// Verify static t('...') key references across src/**/*.{ts,tsx}
const srcDir = path.resolve(__dirname, '../src')
const missingRefs = []
function scanDir(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) {
      scanDir(full)
    } else if (/\.(ts|tsx)$/.test(entry.name)) {
      const code = fs.readFileSync(full, 'utf8')
      const re = /\bt\(\s*['"]([a-zA-Z0-9_.-]+)['"]/g
      let m
      while ((m = re.exec(code)) !== null) {
        const ref = m[1]
        if (ref.includes('.') && !(ref in maps['en.json'])) {
          missingRefs.push(`${path.relative(srcDir, full)}: ${ref}`)
        }
      }
    }
  }
}
scanDir(srcDir)
if (missingRefs.length > 0) {
  console.error('[i18n check failed] Unresolved t() key references:')
  for (const r of missingRefs) console.error(' ', r)
  process.exit(1)
}
console.log('[i18n ok] All static t() key references resolved cleanly.')
