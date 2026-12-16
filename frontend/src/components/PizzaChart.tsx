import { percentileColor } from '../format'

/** Diagramme « pizza » : une part par stat, rayon = centile (0 à 100). */

export type PizzaSeries = {
  id: string
  name: string
  color: string
  /** Centile par axe, null si la stat manque. */
  values: (number | null)[]
}

const SIZE = 520
const CENTER = SIZE / 2
const INNER = 14
const OUTER = 190
const GAP = 0.012

function point(angle: number, radius: number) {
  return [CENTER + radius * Math.sin(angle), CENTER - radius * Math.cos(angle)] as const
}

function wedge(start: number, end: number, radius: number) {
  const [x1, y1] = point(start, INNER)
  const [x2, y2] = point(start, radius)
  const [x3, y3] = point(end, radius)
  const [x4, y4] = point(end, INNER)
  return `M${x1} ${y1}L${x2} ${y2}A${radius} ${radius} 0 0 1 ${x3} ${y3}L${x4} ${y4}A${INNER} ${INNER} 0 0 0 ${x1} ${y1}Z`
}

function radiusOf(value: number) {
  return INNER + ((OUTER - INNER) * Math.max(value, 2)) / 100
}

/** Coupe un libellé en lignes courtes. */
function lines(label: string) {
  const words = label.split(' ')
  const result: string[] = []
  for (const word of words) {
    const last = result.at(-1)
    if (last && (last + ' ' + word).length <= 14)
      result[result.length - 1] = `${last} ${word}`
    else result.push(word)
  }
  return result
}

export function PizzaChart({ axes, series }: { axes: string[]; series: PizzaSeries[] }) {
  const step = (2 * Math.PI) / axes.length
  const [main, ...others] = series
  const comparing = others.length > 0

  return (
    <svg
      className="pizza"
      viewBox={`0 0 ${SIZE} ${SIZE}`}
      role="img"
      aria-label={`Centiles de ${series.map((item) => item.name).join(', ')}`}
    >
      {[25, 50, 75].map((value) => (
        <circle
          key={value}
          className="pizza-ring"
          cx={CENTER}
          cy={CENTER}
          r={radiusOf(value)}
        />
      ))}
      {axes.map((_, index) => {
        const [x, y] = point(index * step, OUTER)
        return (
          <line key={index} className="pizza-spoke" x1={CENTER} y1={CENTER} x2={x} y2={y} />
        )
      })}
      <circle className="pizza-outline" cx={CENTER} cy={CENTER} r={OUTER} />

      {!comparing &&
        main?.values.map((value, index) =>
          value === null ? null : (
            <path
              key={index}
              className="pizza-slice"
              d={wedge(index * step + GAP, (index + 1) * step - GAP, radiusOf(value))}
              fill={percentileColor(value)}
            >
              <title>{`${main.name}, ${axes[index]} : centile ${value}`}</title>
            </path>
          ),
        )}

      {comparing &&
        series.map((item) => {
          const points = item.values.map((value, index) =>
            point(index * step, radiusOf(value ?? 0)),
          )
          return (
            <g key={item.id} className="radar-series" style={{ color: item.color }}>
              <polygon points={points.map(([x, y]) => `${x},${y}`).join(' ')} />
              {points.map(([x, y], index) => (
                <circle key={index} cx={x} cy={y} r={5}>
                  <title>{`${item.name}, ${axes[index]} : centile ${item.values[index] ?? '—'}`}</title>
                </circle>
              ))}
            </g>
          )
        })}

      {!comparing &&
        main?.values.map((value, index) => {
          if (value === null) return null
          const inside = radiusOf(value) - 22 >= 48
          const [x, y] = point(
            (index + 0.5) * step,
            inside ? radiusOf(value) - 22 : radiusOf(value) + 16,
          )
          return (
            <text
              key={index}
              className={`pizza-value ${inside ? '' : 'outside'}`}
              x={x}
              y={y}
            >
              {value}
            </text>
          )
        })}

      {axes.map((label, index) => {
        const angle = (index + (comparing ? 0 : 0.5)) * step
        const [x, y] = point(angle, OUTER + 22)
        const sin = Math.sin(angle)
        const anchor = Math.abs(sin) < 0.2 ? 'middle' : sin > 0 ? 'start' : 'end'
        const parts = lines(label)
        // interligne en em : il suit la taille du texte, agrandie sur téléphone
        const top = y + (Math.cos(angle) < -0.5 ? 6 : 0)
        return (
          <text key={label} className="pizza-label" textAnchor={anchor} x={x} y={top}>
            {parts.map((part, line) => (
              <tspan
                key={line}
                x={x}
                dy={line === 0 ? `${(-(parts.length - 1) * 1.1) / 2}em` : '1.1em'}
              >
                {part}
              </tspan>
            ))}
          </text>
        )
      })}
    </svg>
  )
}
