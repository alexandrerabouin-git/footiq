import { useEffect, useMemo, useRef } from 'react'
import { formatNumber } from '../format'
import type { PlayerHeatmap as Heatmap } from '../types'

/*
 * Carte de chaleur lissée : la grille d'actions (longueur × largeur) est adoucie puis
 * interpolée sur un canevas, avec une échelle de couleur continue. Repère : l'attaque va
 * de gauche à droite ; le haut du terrain est le couloir gauche du joueur.
 */

const PX_W = 525
const PX_H = 340
// échelle : transparent -> jaune -> orange -> rouge
const RAMP: [number, [number, number, number, number]][] = [
  [0, [255, 240, 140, 0]],
  [0.12, [255, 236, 120, 0.28]],
  [0.35, [255, 205, 70, 0.6]],
  [0.6, [255, 145, 40, 0.8]],
  [0.82, [240, 80, 40, 0.88]],
  [1, [205, 30, 45, 0.95]],
]

function colorAt(t: number) {
  for (let i = 1; i < RAMP.length; i++) {
    const [t1, c1] = RAMP[i]
    const [t0, c0] = RAMP[i - 1]
    if (t <= t1) {
      const k = (t - t0) / (t1 - t0 || 1)
      return c0.map((v, j) => v + (c1[j] - v) * k)
    }
  }
  return RAMP[RAMP.length - 1][1]
}

/** Lissage gaussien 3×3 de la grille (adoucit les cases isolées). */
function smooth(grid: number[][]) {
  const kernel = [
    [1, 2, 1],
    [2, 4, 2],
    [1, 2, 1],
  ]
  return grid.map((column, x) =>
    column.map((_, y) => {
      let sum = 0
      let weight = 0
      for (let dx = -1; dx <= 1; dx++)
        for (let dy = -1; dy <= 1; dy++) {
          const v = grid[x + dx]?.[y + dy]
          if (v === undefined) continue
          const w = kernel[dx + 1][dy + 1]
          sum += v * w
          weight += w
        }
      return sum / weight
    }),
  )
}

/** Grille lissée, celle qui est dessinée (deux passes de lissage). */
function smoothedGrid(heatmap: Heatmap) {
  const { length: L, width: W } = heatmap
  const raw = Array.from({ length: L }, () => Array<number>(W).fill(0))
  for (const cell of heatmap.cells) if (raw[cell.x]) raw[cell.x][cell.y] = cell.actions
  return smooth(smooth(raw))
}

/** Zone la plus fréquentée : la case la plus chaude de la carte lissée. Le dessin interpole
 * entre les centres des cases, son maximum tombe donc au centre de cette case. */
function peakOf(grid: number[][]) {
  let bx = 0
  let by = 0
  grid.forEach((column, x) =>
    column.forEach((v, y) => {
      if (v > grid[bx][by]) {
        bx = x
        by = y
      }
    }),
  )
  return { x: bx, y: by }
}

type Zones = {
  thirds: { label: string; share: number }[]
  lanes: { label: string; share: number }[]
  summary: string
}

function zones(heatmap: Heatmap): Zones {
  const { length: L, width: W } = heatmap
  const total = heatmap.cells.reduce((sum, cell) => sum + cell.actions, 0) || 1
  const share = (keep: (x: number, y: number) => boolean) =>
    heatmap.cells.reduce((sum, c) => sum + (keep(c.x, c.y) ? c.actions : 0), 0) / total
  const thirds = [
    { label: 'Tiers défensif', share: share((x) => x < L / 3) },
    { label: 'Tiers médian', share: share((x) => x >= L / 3 && x < (2 * L) / 3) },
    { label: 'Tiers offensif', share: share((x) => x >= (2 * L) / 3) },
  ]
  const lanes = [
    { label: 'Couloir gauche', share: share((_, y) => y >= (2 * W) / 3) },
    { label: 'Axe', share: share((_, y) => y >= W / 3 && y < (2 * W) / 3) },
    { label: 'Couloir droit', share: share((_, y) => y < W / 3) },
  ]
  const topThird = [...thirds].sort((a, b) => b.share - a.share)[0]
  const topLane = [...lanes].sort((a, b) => b.share - a.share)[0]
  const pct = (v: number) => `${Math.round(v * 100)} %`
  const where =
    topLane.share >= 0.5
      ? topLane.label === 'Axe'
        ? 'surtout dans l’axe'
        : `surtout côté ${topLane.label === 'Couloir gauche' ? 'gauche' : 'droit'}`
      : 'sur toute la largeur'
  const summary =
    topThird.share >= 0.45
      ? `${pct(topThird.share)} de ses actions dans le ${topThird.label.toLowerCase()}, ${where} (${pct(topLane.share)}).`
      : `Actions réparties sur toute la longueur du terrain, ${where}.`
  return { thirds, lanes, summary }
}

export function PlayerHeatmap({ heatmap }: { heatmap: Heatmap }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const info = useMemo(() => zones(heatmap), [heatmap])
  const grid = useMemo(() => smoothedGrid(heatmap), [heatmap])
  const peak = useMemo(() => peakOf(grid), [grid])

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    const { length: L, width: W } = heatmap
    const max = Math.max(...grid.flat()) || 1
    const image = ctx.createImageData(PX_W, PX_H)
    for (let py = 0; py < PX_H; py++) {
      // haut de l'image = couloir gauche (y élevé)
      const gy = Math.min(Math.max((1 - (py + 0.5) / PX_H) * W - 0.5, 0), W - 1)
      const y0 = Math.floor(gy)
      const y1 = Math.min(y0 + 1, W - 1)
      const fy = gy - y0
      for (let px = 0; px < PX_W; px++) {
        const gx = Math.min(Math.max(((px + 0.5) / PX_W) * L - 0.5, 0), L - 1)
        const x0 = Math.floor(gx)
        const x1 = Math.min(x0 + 1, L - 1)
        const fx = gx - x0
        const v =
          grid[x0][y0] * (1 - fx) * (1 - fy) +
          grid[x1][y0] * fx * (1 - fy) +
          grid[x0][y1] * (1 - fx) * fy +
          grid[x1][y1] * fx * fy
        const [r, g, b, a] = colorAt(Math.sqrt(v / max))
        const i = (py * PX_W + px) * 4
        image.data[i] = r
        image.data[i + 1] = g
        image.data[i + 2] = b
        image.data[i + 3] = a * 255
      }
    }
    ctx.putImageData(image, 0, 0)
  }, [heatmap, grid])

  const peakLeft = ((peak.x + 0.5) / heatmap.length) * 100
  const peakTop = (1 - (peak.y + 0.5) / heatmap.width) * 100

  return (
    <section className="player-heatmap-section">
      <div className="player-heatmap-heading">
        <h3>Carte des actions</h3>
        <span>
          {formatNumber(heatmap.actions, 2)} actions / 90 min ·{' '}
          {formatNumber(heatmap.matches)} matchs
        </span>
      </div>
      <p className="heatmap-summary">{info.summary}</p>
      <div
        className="heatmap-pitch"
        role="img"
        aria-label={`Carte de chaleur : ${info.summary}`}
      >
        <canvas ref={canvasRef} width={PX_W} height={PX_H} />
        <span
          className="heatmap-peak"
          style={{ left: `${peakLeft}%`, top: `${peakTop}%` }}
          title="Zone la plus fréquentée"
        />
        <span className="heatmap-side top">Couloir gauche</span>
        <span className="heatmap-side bottom">Couloir droit</span>
      </div>
      <div className="player-heatmap-axis">
        <span>Son but</span>
        <span>Direction de l’attaque</span>
      </div>
      <div className="heatmap-legend">
        <span>Peu d’actions</span>
        <i />
        <span>Beaucoup</span>
        <span className="heatmap-legend-peak">Zone la plus fréquentée</span>
      </div>
      <div className="heatmap-zones">
        {[
          { title: 'Par tiers', rows: info.thirds },
          { title: 'Par couloir', rows: info.lanes },
        ].map((group) => (
          <div key={group.title} className="heatmap-zone-group">
            <h4>{group.title}</h4>
            {group.rows.map((row) => (
              <div key={row.label} className="heatmap-zone">
                <span>{row.label}</span>
                <span className="heatmap-zone-bar">
                  <span style={{ width: `${Math.round(row.share * 100)}%` }} />
                </span>
                <strong>{Math.round(row.share * 100)} %</strong>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}
