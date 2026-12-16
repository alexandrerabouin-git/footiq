import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Crest } from './ui'
import { trimZeros } from '../format'

export type ScatterPoint = {
  id: string
  name: string
  detail: string
  imageUrl: string | null
  fallback: string
  /** Club du joueur : son logo sert de point. */
  club?: { name: string; imageUrl: string | null }
  x: number
  y: number
}

export type ScatterAxis = {
  label: string
  lowerIsBetter?: boolean
  format: (value: number) => string
}

const MARGIN = { top: 20, right: 24, bottom: 56, left: 64 }
const MAX_LABELS = 12
const HOVER_DISTANCE = 32

/** Graduations « rondes » couvrant les valeurs. */
function scaleTicks(values: number[], count: number) {
  let min = Math.min(...values)
  let max = Math.max(...values)
  if (min === max) {
    min -= 1
    max += 1
  }
  const raw = (max - min) / count
  const power = 10 ** Math.floor(Math.log10(raw))
  const step =
    [1, 2, 5, 10].map((factor) => factor * power).find((item) => item >= raw) ?? raw
  const first = Math.floor(min / step)
  const last = Math.ceil(max / step)
  return Array.from({ length: last - first + 1 }, (_, index) =>
    Number(((first + index) * step).toPrecision(12)),
  )
}

function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const middle = sorted.length >> 1
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2
}

/** Plus il y a de points, plus les logos sont petits. */
function logoSize(count: number, width: number) {
  const size = count <= 40 ? 30 : count <= 120 ? 26 : count <= 400 ? 19 : 14
  return width < 560 ? Math.max(11, Math.round(size * 0.7)) : size
}

function logoOf(point: ScatterPoint) {
  return point.club ? point.club.imageUrl : point.imageUrl
}

type Placed = ScatterPoint & { px: number; py: number }

/** Étiquette les points les plus éloignés du centre, sans chevauchement. */
function pickLabels(points: Placed[], width: number, markerSize: number) {
  if (points.length === 0) return []
  const spread = (values: number[]) => Math.max(...values) - Math.min(...values) || 1
  const mx = median(points.map(({ px }) => px))
  const my = median(points.map(({ py }) => py))
  const sx = spread(points.map(({ px }) => px))
  const sy = spread(points.map(({ py }) => py))
  const limit = width < 560 ? 5 : MAX_LABELS
  const boxes: { left: number; right: number; top: number; bottom: number }[] = []
  const labels: { point: Placed; left: boolean }[] = []
  const ranked = [...points].sort(
    (a, b) =>
      Math.hypot((b.px - mx) / sx, (b.py - my) / sy) -
      Math.hypot((a.px - mx) / sx, (a.py - my) / sy),
  )
  for (const point of ranked.slice(0, limit * 3)) {
    if (labels.length >= limit) break
    const length = point.name.length * 7.2
    const gap = markerSize / 2 + 5
    for (const left of [false, true]) {
      const start = left ? point.px - gap - length : point.px + gap
      const box = {
        left: start,
        right: start + length,
        top: point.py - 9,
        bottom: point.py + 9,
      }
      const half = markerSize / 2
      const clash =
        box.left < MARGIN.left ||
        box.right > width - 4 ||
        boxes.some(
          (other) =>
            box.left < other.right &&
            box.right > other.left &&
            box.top < other.bottom &&
            box.bottom > other.top,
        ) ||
        points.some(
          (other) =>
            other.id !== point.id &&
            other.px + half > box.left &&
            other.px - half < box.right &&
            other.py + half > box.top + 3 &&
            other.py - half < box.bottom - 3,
        )
      if (clash) continue
      boxes.push(box)
      labels.push({ point, left })
      break
    }
  }
  return labels
}

export function ScatterChart({
  points,
  x,
  y,
  people = false,
  searchLabel,
  onPick,
}: {
  points: ScatterPoint[]
  x: ScatterAxis
  y: ScatterAxis
  /** Points de joueurs (photo ronde dans la bulle) plutôt que de clubs. */
  people?: boolean
  searchLabel: string
  /** Ouvre la fiche du point cliqué. */
  onPick?: (id: string) => void
}) {
  // Souris : un clic sur un point ouvre sa fiche. Écran tactile : le premier toucher montre
  // l'infobulle, qui porte un bouton pour ouvrir la fiche.
  const [touch, setTouch] = useState(false)
  const frameRef = useRef<HTMLDivElement>(null)
  const listId = useId()
  const [width, setWidth] = useState(900)
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  useEffect(() => {
    const frame = frameRef.current
    if (!frame) return
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(entry.contentRect.width)
    })
    observer.observe(frame)
    return () => observer.disconnect()
  }, [])

  const height = Math.round(Math.min(640, Math.max(400, width * 0.6)))
  const markerSize = logoSize(points.length, width)

  const chart = useMemo(() => {
    const xValues = points.map((point) => point.x)
    const yValues = points.map((point) => point.y)
    const xTicks = scaleTicks(xValues, width < 560 ? 4 : 8)
    const yTicks = scaleTicks(yValues, 6)
    const scale = (ticks: number[], from: number, to: number) => (value: number) =>
      from + ((value - ticks[0]) / (ticks[ticks.length - 1] - ticks[0])) * (to - from)
    const scaleX = scale(xTicks, MARGIN.left, width - MARGIN.right)
    const scaleY = scale(yTicks, height - MARGIN.bottom, MARGIN.top)
    const placed: Placed[] = points.map((point) => ({
      ...point,
      px: scaleX(point.x),
      py: scaleY(point.y),
    }))
    return {
      xTicks,
      yTicks,
      scaleX,
      scaleY,
      placed,
      medianX: median(xValues),
      medianY: median(yValues),
      labels: pickLabels(placed, width, markerSize),
    }
  }, [height, markerSize, points, width])

  // Mémorisé : le survol ne redessine pas tous les logos.
  const marks = useMemo(
    () =>
      chart.placed.map((point) => {
        const logo = logoOf(point)
        return logo ? (
          <image
            key={point.id}
            href={logo}
            x={point.px - markerSize / 2}
            y={point.py - markerSize / 2}
            width={markerSize}
            height={markerSize}
          />
        ) : (
          <circle key={point.id} cx={point.px} cy={point.py} r={4} />
        )
      }),
    [chart, markerSize],
  )

  const search = query.trim().toLocaleLowerCase('fr')
  const found =
    search.length < 2
      ? undefined
      : (chart.placed.find((point) => point.name.toLocaleLowerCase('fr') === search) ??
        chart.placed.find((point) => point.name.toLocaleLowerCase('fr').includes(search)))
  const hovered = chart.placed.find((point) => point.id === hoveredId)
  const active = hovered ?? found
  const activeSize = Math.max(markerSize, 24)
  const labels = chart.labels.filter(({ point }) => point.id !== active?.id)

  function handlePointer(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const px = event.clientX - bounds.left
    const py = event.clientY - bounds.top
    let nearest: Placed | undefined
    let best = HOVER_DISTANCE
    for (const point of chart.placed) {
      const distance = Math.hypot(point.px - px, point.py - py)
      if (distance < best) {
        best = distance
        nearest = point
      }
    }
    setHoveredId(nearest?.id ?? null)
  }

  const axisTitle = (axis: ScatterAxis) =>
    axis.lowerIsBetter ? `${axis.label} (plus bas = mieux)` : axis.label

  return (
    <div className="scatter">
      <div className="scatter-head">
        <p>
          <strong>{y.label}</strong> selon <strong>{x.label}</strong>
        </p>
        <label className="search-box">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="10.8" cy="10.8" r="6.8" />
            <path d="m16 16 4.5 4.5" />
          </svg>
          <input
            type="search"
            list={listId}
            value={query}
            placeholder={searchLabel}
            aria-label={searchLabel}
            onChange={(event) => setQuery(event.target.value)}
          />
          <datalist id={listId}>
            {search.length >= 2 &&
              points
                .filter((point) => point.name.toLocaleLowerCase('fr').includes(search))
                .slice(0, 12)
                .map((point) => <option key={point.id} value={point.name} />)}
          </datalist>
        </label>
      </div>
      {search.length >= 2 && !found && (
        <p className="scatter-note">Aucun résultat avec les filtres actuels.</p>
      )}
      <div className="scatter-frame" ref={frameRef}>
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={`Nuage de ${points.length} points : ${y.label} selon ${x.label}`}
          className={onPick && hoveredId ? 'is-pickable' : undefined}
          onPointerMove={handlePointer}
          onPointerDown={(event) => {
            setTouch(event.pointerType !== 'mouse')
            handlePointer(event)
          }}
          onClick={() => {
            if (onPick && hoveredId && !touch) onPick(hoveredId)
          }}
          onPointerLeave={(event) => event.pointerType === 'mouse' && setHoveredId(null)}
        >
          {chart.xTicks.map((tick) => (
            <g key={tick}>
              <line
                className="scatter-grid"
                x1={chart.scaleX(tick)}
                x2={chart.scaleX(tick)}
                y1={MARGIN.top}
                y2={height - MARGIN.bottom}
              />
              <text
                className="scatter-tick"
                x={chart.scaleX(tick)}
                y={height - MARGIN.bottom + 19}
                textAnchor="middle"
              >
                {trimZeros(x.format(tick))}
              </text>
            </g>
          ))}
          {chart.yTicks.map((tick) => (
            <g key={tick}>
              <line
                className="scatter-grid"
                x1={MARGIN.left}
                x2={width - MARGIN.right}
                y1={chart.scaleY(tick)}
                y2={chart.scaleY(tick)}
              />
              <text
                className="scatter-tick"
                x={MARGIN.left - 10}
                y={chart.scaleY(tick) + 4}
                textAnchor="end"
              >
                {trimZeros(y.format(tick))}
              </text>
            </g>
          ))}
          <line
            className="scatter-median"
            x1={chart.scaleX(chart.medianX)}
            x2={chart.scaleX(chart.medianX)}
            y1={MARGIN.top}
            y2={height - MARGIN.bottom}
          />
          <line
            className="scatter-median"
            x1={MARGIN.left}
            x2={width - MARGIN.right}
            y1={chart.scaleY(chart.medianY)}
            y2={chart.scaleY(chart.medianY)}
          />
          <text
            className="scatter-title"
            x={(MARGIN.left + width - MARGIN.right) / 2}
            y={height - 12}
            textAnchor="middle"
          >
            {axisTitle(x)}
          </text>
          <text
            className="scatter-title"
            transform={`translate(16 ${(MARGIN.top + height - MARGIN.bottom) / 2}) rotate(-90)`}
            textAnchor="middle"
          >
            {axisTitle(y)}
          </text>

          <g className={active ? 'scatter-marks dimmed' : 'scatter-marks'}>{marks}</g>
          {labels.map(({ point, left }) => (
            <text
              key={point.id}
              className="scatter-label"
              x={left ? point.px - markerSize / 2 - 5 : point.px + markerSize / 2 + 5}
              y={point.py + 4}
              textAnchor={left ? 'end' : 'start'}
            >
              {point.name}
            </text>
          ))}
          {active && (
            <>
              <circle
                className="scatter-active"
                cx={active.px}
                cy={active.py}
                r={logoOf(active) ? activeSize / 2 + 5 : 7}
              />
              {logoOf(active) && (
                <image
                  href={logoOf(active) ?? undefined}
                  x={active.px - activeSize / 2}
                  y={active.py - activeSize / 2}
                  width={activeSize}
                  height={activeSize}
                />
              )}
            </>
          )}
        </svg>
        {active && (
          <div
            className="scatter-tooltip"
            role="status"
            style={{
              left: Math.max(0, Math.min(active.px - 115, width - 230)),
              ...(active.py > height / 2
                ? { bottom: height - active.py + 26 }
                : { top: active.py + 26 }),
            }}
          >
            <div className="scatter-who">
              <Crest
                className={
                  people
                    ? 'ranking-entity-icon ranking-player-icon'
                    : 'ranking-entity-icon'
                }
                imageUrl={active.imageUrl}
                fallback={active.fallback}
              />
              <div>
                <strong>{active.name}</strong>
                <span>{active.detail}</span>
              </div>
              {active.club &&
                (active.club.imageUrl ? (
                  <img
                    className="scatter-club"
                    src={active.club.imageUrl}
                    alt={active.club.name}
                  />
                ) : (
                  <span>{active.club.name}</span>
                ))}
            </div>
            <dl>
              <div>
                <dt>{x.label}</dt>
                <dd>{x.format(active.x)}</dd>
              </div>
              <div>
                <dt>{y.label}</dt>
                <dd>{y.format(active.y)}</dd>
              </div>
            </dl>
            {onPick &&
              (!touch ? (
                <p className="scatter-open">Clic : ouvrir la fiche</p>
              ) : (
                <button
                  type="button"
                  className="scatter-open"
                  onClick={() => onPick(active.id)}
                >
                  Voir la fiche →
                </button>
              ))}
          </div>
        )}
      </div>
      <p className="scatter-note">Pointillés : médiane des points affichés.</p>
    </div>
  )
}
