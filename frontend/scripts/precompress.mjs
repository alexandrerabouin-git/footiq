// Après `vite build` : une copie .br (Brotli, le plus léger) et .gz de chaque fichier texte.
// Caddy sert directement la bonne copie (file_server precompressed) : rien à compresser en ligne.
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { brotliCompressSync, constants, gzipSync } from 'node:zlib'

const TEXT = /\.(js|css|html|svg|json|webmanifest|txt)$/
let saved = 0

function walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) walk(path)
    else if (TEXT.test(name)) compress(path)
  }
}

function compress(path) {
  const raw = readFileSync(path)
  if (raw.length < 1024) return
  const br = brotliCompressSync(raw, {
    params: {
      [constants.BROTLI_PARAM_QUALITY]: 11,
      [constants.BROTLI_PARAM_SIZE_HINT]: raw.length,
    },
  })
  writeFileSync(`${path}.br`, br)
  writeFileSync(`${path}.gz`, gzipSync(raw, { level: 9 }))
  saved += raw.length - br.length
}

walk(process.argv[2] ?? 'dist')
console.log(`precompress: ${Math.round(saved / 1024)} kB économisés (Brotli)`)
