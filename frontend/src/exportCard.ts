import { SEASON } from './api'
import type { PlayerPortrait } from './types'

/**
 * Carte de profil en PNG, au format des aperçus de liens (1200 × 630), à partager sur
 * LinkedIn ou ailleurs. Dessinée dans le navigateur ; les photos passent par /api/image
 * (le CDN des photos n'autorise pas leur lecture directe par une page).
 */
const W = 1200
const H = 630
const FONT = "'Plus Jakarta Sans Variable', system-ui, sans-serif"

function loadImage(url: string | null): Promise<HTMLImageElement | null> {
  if (!url) return Promise.resolve(null)
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => resolve(null)
    image.src = `/api/image?src=${encodeURIComponent(url)}`
  })
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, r)
}

function fitText(ctx: CanvasRenderingContext2D, text: string, max: number) {
  if (ctx.measureText(text).width <= max) return text
  let cut = text
  while (cut.length > 1 && ctx.measureText(`${cut}…`).width > max) cut = cut.slice(0, -1)
  return `${cut}…`
}

function pctColor(value: number) {
  return value >= 80
    ? '#1fd38f'
    : value >= 60
      ? '#55c76a'
      : value >= 40
        ? '#b5b820'
        : value >= 20
          ? '#e8890c'
          : '#e2574c'
}

export async function exportPlayerCard(p: PlayerPortrait) {
  await document.fonts?.ready
  const canvas = document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const [photo, crest] = await Promise.all([
    loadImage(p.image_url),
    loadImage(p.team_image_url),
  ])

  // fond
  const bg = ctx.createLinearGradient(0, 0, W, H)
  bg.addColorStop(0, '#0b1022')
  bg.addColorStop(1, '#1b1f4b')
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, W, H)
  ctx.fillStyle = 'rgba(99, 102, 241, 0.18)'
  ctx.beginPath()
  ctx.arc(W - 60, -40, 320, 0, Math.PI * 2)
  ctx.fill()

  // photo
  const cx = 150
  const cy = 190
  ctx.save()
  ctx.beginPath()
  ctx.arc(cx, cy, 90, 0, Math.PI * 2)
  ctx.fillStyle = '#e4e4fb'
  ctx.fill()
  ctx.clip()
  if (photo) ctx.drawImage(photo, cx - 90, cy - 90, 180, 180)
  else {
    ctx.fillStyle = '#4338ca'
    ctx.font = `800 64px ${FONT}`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(
      p.name
        .split(' ')
        .map((w) => w[0])
        .slice(0, 2)
        .join(''),
      cx,
      cy,
    )
  }
  ctx.restore()
  ctx.strokeStyle = '#8b8cf8'
  ctx.lineWidth = 4
  ctx.beginPath()
  ctx.arc(cx, cy, 92, 0, Math.PI * 2)
  ctx.stroke()

  // identité
  ctx.textAlign = 'left'
  ctx.textBaseline = 'alphabetic'
  ctx.fillStyle = '#a5b4fc'
  ctx.font = `700 22px ${FONT}`
  ctx.fillText((p.position_detail ?? p.position ?? '').toUpperCase(), 280, 128)
  ctx.fillStyle = '#ffffff'
  ctx.font = `800 64px ${FONT}`
  ctx.fillText(fitText(ctx, p.name, 640), 280, 196)
  let x = 280
  if (crest) {
    ctx.drawImage(crest, x, 222, 32, 32)
    x += 42
  }
  ctx.fillStyle = 'rgba(255,255,255,0.8)'
  ctx.font = `600 26px ${FONT}`
  ctx.fillText(fitText(ctx, [p.team, p.league].filter(Boolean).join(' · '), 600), x, 248)

  if (p.role) {
    ctx.font = `700 22px ${FONT}`
    const width = ctx.measureText(p.role.name).width + 36
    roundRect(ctx, 280, 274, width, 42, 21)
    ctx.fillStyle = '#5b5bd6'
    ctx.fill()
    ctx.fillStyle = '#ffffff'
    ctx.fillText(p.role.name, 298, 302)
  }

  // faits
  const facts = [
    p.age ? [`${p.age} ans`, 'Âge'] : null,
    [`${Math.round(p.playing_time_pct)} %`, 'Temps de jeu'],
    p.market_value_eur
      ? [
          `${(p.market_value_eur / 1e6).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} M€`,
          'Valeur',
        ]
      : null,
    p.role ? [`${p.role.score}`, 'Correspondance au rôle'] : null,
  ].filter(Boolean) as string[][]
  facts.forEach(([value, label], i) => {
    const fx = 940
    const fy = 118 + i * 76
    ctx.fillStyle = '#ffffff'
    ctx.font = `800 36px ${FONT}`
    ctx.fillText(value, fx, fy)
    ctx.fillStyle = 'rgba(255,255,255,0.6)'
    ctx.font = `600 18px ${FONT}`
    ctx.fillText(label, fx, fy + 26)
  })

  // points forts : centiles
  ctx.fillStyle = '#a5b4fc'
  ctx.font = `700 20px ${FONT}`
  ctx.fillText(
    `POINTS FORTS · CENTILES FACE AU POSTE, ${p.tier_of.toUpperCase()}`,
    70,
    372,
  )
  const stats = (p.strengths.length ? p.strengths : p.key_stats).slice(0, 4)
  stats.forEach((stat, i) => {
    const y = 392 + i * 44
    const pct = Math.round(stat.percentile ?? 0)
    ctx.fillStyle = '#ffffff'
    ctx.font = `600 22px ${FONT}`
    ctx.fillText(fitText(ctx, stat.label, 420), 70, y + 20)
    roundRect(ctx, 520, y + 4, 520, 18, 9)
    ctx.fillStyle = 'rgba(255,255,255,0.1)'
    ctx.fill()
    roundRect(ctx, 520, y + 4, Math.max(18, (520 * pct) / 100), 18, 9)
    ctx.fillStyle = pctColor(pct)
    ctx.fill()
    ctx.fillStyle = '#ffffff'
    ctx.font = `800 24px ${FONT}`
    ctx.fillText(String(pct), 1060, y + 22)
  })

  // pied
  ctx.fillStyle = 'rgba(255,255,255,0.55)'
  ctx.font = `600 18px ${FONT}`
  ctx.fillText(`FootIQ · saison ${SEASON} · données par 90 minutes`, 70, H - 28)
  ctx.textAlign = 'right'
  ctx.fillText(window.location.host, W - 70, H - 28)

  const link = document.createElement('a')
  const slug = p.name
    .toLowerCase()
    .normalize('NFD')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
  link.download = `footiq-${slug}.png`
  link.href = canvas.toDataURL('image/png')
  link.click()
}
