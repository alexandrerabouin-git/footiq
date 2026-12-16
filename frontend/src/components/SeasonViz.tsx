import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { formatNumber, trimZeros } from '../format'

/* Repères du terrain (fournisseur) : 105 × 68 m, l'équipe attaque vers x croissant. */
const LENGTH = 105
const WIDTH = 68

export type FormMatch = {
  match_id: string
  date: string
  home: boolean
  opponent: string | null
  opponent_image_url: string | null
  score: string | null
  result: 'W' | 'D' | 'L' | null
  minutes: number | null
  rating: number | null
  xg: number | null
  xa: number | null
  goals: number | null
  assists: number | null
}

export type Shot = {
  x: number
  y: number
  xg: number
  outcome: 'goal' | 'on_target' | 'off_target' | 'blocked' | 'post'
  minute: number | null
  situation: string | null
  body: string | null
  date: string
}

export type PassNetworkData = {
  matches: number
  nodes: {
    id: string
    name: string
    shirt: number | null
    x: number
    y: number
    passes: number
    matches: number
  }[]
  edges: { a: string; b: string; passes: number }[]
}

const shortDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'short',
  })

const RESULT_LABEL = { W: 'V', D: 'N', L: 'D' } as const

/* ------------------------------------------------------------------ forme */

const METRICS = [
  { key: 'rating', label: 'Note', digits: 1, hint: 'Note du match, sur 10' },
  { key: 'xg', label: 'xG', digits: 2, hint: 'Qualité des occasions de tir' },
  { key: 'xa', label: 'xA', digits: 2, hint: 'Qualité des occasions offertes' },
  { key: 'minutes', label: 'Minutes', digits: 0, hint: 'Temps de jeu' },
] as const

type MetricKey = (typeof METRICS)[number]['key']

/** Moyenne glissante sur les `size` derniers matchs (valeurs manquantes ignorées). */
function rolling(values: (number | null)[], size: number) {
  return values.map((_, i) => {
    const window = values
      .slice(Math.max(0, i - size + 1), i + 1)
      .filter((v) => v !== null)
    return window.length
      ? window.reduce((a, b) => a + (b as number), 0) / window.length
      : null
  })
}

export function FormChart({ form }: { form: FormMatch[] }) {
  const [metric, setMetric] = useState<MetricKey>('rating')
  const [width, setWidth] = useState(1100)
  const plotRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const node = plotRef.current
    if (!node) return
    const measure = () => setWidth(node.clientWidth || 1100)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  const [hover, setHover] = useState<number | null>(null)
  const info = METRICS.find((m) => m.key === metric) ?? METRICS[0]
  const values = form.map((match) => match[metric])
  const trend = rolling(values, 5)
  const present = values.filter((v): v is number => v !== null)
  const max =
    metric === 'rating'
      ? 10
      : metric === 'minutes'
        ? 90
        : Math.max(0.5, ...present.map((v) => v * 1.15))
  const min = metric === 'rating' ? Math.max(0, Math.min(5, ...present) - 0.5) : 0

  // Largeur réelle du graphique : les textes gardent leur taille sur mobile
  const W = Math.max(300, Math.round(width))
  const H = W < 600 ? 200 : 230
  const pad = { l: 36, r: 12, t: 12, b: 28 }
  const plotW = W - pad.l - pad.r
  const plotH = H - pad.t - pad.b
  const step = plotW / Math.max(1, form.length)
  const yOf = (v: number) => pad.t + plotH - ((v - min) / (max - min || 1)) * plotH
  const ticks = [min, (min + max) / 2, max]
  const average = present.length
    ? present.reduce((a, b) => a + b, 0) / present.length
    : null
  const line = trend
    .map((v, i) => (v === null ? null : `${pad.l + step * (i + 0.5)},${yOf(v)}`))
    .filter(Boolean)
    .join(' ')
  const shown = hover !== null ? form[hover] : null

  return (
    <div className="form-chart">
      <div className="form-head">
        <div className="mode-switch form-metrics" role="group" aria-label="Statistique">
          {METRICS.map((m) => (
            <button
              key={m.key}
              type="button"
              aria-pressed={metric === m.key}
              onClick={() => setMetric(m.key)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <p className="form-summary">
          {average !== null && (
            <>
              Moyenne <strong>{formatNumber(average, info.digits)}</strong> · courbe :
              moyenne glissante sur 5 matchs
            </>
          )}
        </p>
      </div>
      <div className="form-plot" ref={plotRef}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label={`${info.hint}, match par match`}
          onMouseLeave={() => setHover(null)}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line
                x1={pad.l}
                x2={W - pad.r}
                y1={yOf(t)}
                y2={yOf(t)}
                className="viz-grid"
              />
              <text x={pad.l - 6} y={yOf(t) + 4} className="viz-axis" textAnchor="end">
                {trimZeros(formatNumber(t, metric === 'minutes' ? 0 : 1))}
              </text>
            </g>
          ))}
          {form.map((match, i) => {
            const v = values[i]
            const x = pad.l + step * i + step * 0.18
            const bw = step * 0.64
            return (
              <g
                key={match.match_id}
                onMouseEnter={() => setHover(i)}
                onFocus={() => setHover(i)}
                tabIndex={0}
                aria-label={`${shortDate(match.date)}, ${match.opponent ?? ''} : ${v === null ? 'non noté' : formatNumber(v, info.digits)}`}
              >
                <rect
                  x={pad.l + step * i}
                  y={pad.t}
                  width={step}
                  height={plotH}
                  fill="transparent"
                />
                {v !== null && (
                  <rect
                    x={x}
                    y={yOf(v)}
                    width={bw}
                    height={Math.max(2, pad.t + plotH - yOf(v))}
                    rx={Math.min(4, bw / 2)}
                    className={`form-bar ${hover === i ? 'is-hover' : ''}`}
                  />
                )}
                <circle
                  cx={pad.l + step * (i + 0.5)}
                  cy={H - 12}
                  r={4}
                  className={`form-result r-${match.result ?? 'none'}`}
                />
              </g>
            )
          })}
          {line && <polyline points={line} className="form-trend" />}
        </svg>
        {shown && (
          <div
            className="viz-tooltip"
            style={{ left: `${((pad.l + step * ((hover ?? 0) + 0.5)) / W) * 100}%` }}
          >
            <strong>
              {shown.home ? 'vs' : 'à'} {shown.opponent}
            </strong>
            <span>
              {shortDate(shown.date)}
              {shown.score && ` · ${shown.score}`}
              {shown.result && ` (${RESULT_LABEL[shown.result]})`}
            </span>
            <span>
              {formatNumber(shown.minutes ?? 0, 0)} min
              {shown.rating !== null && ` · note ${formatNumber(shown.rating, 1)}`}
            </span>
            <span>
              xG {formatNumber(shown.xg ?? 0, 2)} · xA {formatNumber(shown.xa ?? 0, 2)}
              {(shown.goals ?? 0) > 0 &&
                ` · ${shown.goals} but${(shown.goals ?? 0) > 1 ? 's' : ''}`}
              {(shown.assists ?? 0) > 0 &&
                ` · ${shown.assists} passe${(shown.assists ?? 0) > 1 ? 's' : ''} déc.`}
            </span>
          </div>
        )}
      </div>
      <div className="viz-legend">
        <span>
          <i className="lg-bar" /> {info.label} du match
        </span>
        <span>
          <i className="lg-line" /> Moyenne sur 5 matchs
        </span>
        <span>
          <i className="lg-dot r-W" /> Victoire <i className="lg-dot r-D" /> Nul{' '}
          <i className="lg-dot r-L" /> Défaite
        </span>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ carte des tirs */

const OUTCOMES = {
  goal: 'But',
  on_target: 'Cadré',
  off_target: 'Non cadré',
  blocked: 'Contré',
  post: 'Poteau',
} as const

/** Profondeur affichée (m) : les tirs partent presque tous des 35 derniers mètres. */
const SHOT_DEPTH = 36

/** Dernier tiers vu de face, but en haut. */
function HalfPitch({ children }: { children: React.ReactNode }) {
  // repère : px = y (0 → 68), py = 105 − x (0 au but → SHOT_DEPTH)
  return (
    <svg
      viewBox={`-2 -4 72 ${SHOT_DEPTH + 6}`}
      className="pitch-svg"
      role="img"
      aria-label="Carte des tirs"
    >
      <rect x={0} y={0} width={WIDTH} height={SHOT_DEPTH} className="pitch-turf" />
      <g className="pitch-lines">
        <path d={`M 0 ${SHOT_DEPTH} V 0 H ${WIDTH} V ${SHOT_DEPTH}`} />
        <rect x={13.84} y={0} width={40.32} height={16.5} />
        <rect x={24.84} y={0} width={18.32} height={5.5} />
        <circle cx={34} cy={11} r={0.4} className="pitch-spot" />
        <path d="M 26.7 16.5 A 9.15 9.15 0 0 0 41.3 16.5" />
        <rect x={30.34} y={-2} width={7.32} height={2} className="pitch-goal" />
      </g>
      {children}
    </svg>
  )
}

export function ShotMap({ shots }: { shots: Shot[] }) {
  const [hover, setHover] = useState<number | null>(null)
  const goals = shots.filter((s) => s.outcome === 'goal').length
  const xg = shots.reduce((a, s) => a + s.xg, 0)
  const onTarget = shots.filter(
    (s) => s.outcome === 'goal' || s.outcome === 'on_target',
  ).length
  // les plus gros xG dessinés en dernier, pour rester visibles
  const ordered = useMemo(
    () => shots.map((s, i) => ({ s, i })).sort((a, b) => a.s.xg - b.s.xg),
    [shots],
  )
  const shown = hover !== null ? shots[hover] : null
  if (!shots.length)
    return <p className="portrait-hint">Aucun tir en championnat cette saison.</p>
  return (
    <div className="shot-map">
      <dl className="viz-stats">
        <div>
          <dt>Tirs</dt>
          <dd>{shots.length}</dd>
        </div>
        <div>
          <dt>Cadrés</dt>
          <dd>{onTarget}</dd>
        </div>
        <div>
          <dt>Buts</dt>
          <dd>{goals}</dd>
        </div>
        <div>
          <dt>xG total</dt>
          <dd>{formatNumber(xg, 2)}</dd>
        </div>
        <div>
          <dt>xG / tir</dt>
          <dd>{formatNumber(xg / shots.length, 2)}</dd>
        </div>
      </dl>
      <div className="shot-pitch">
        <HalfPitch>
          {ordered.map(({ s, i }) => (
            <circle
              key={i}
              cx={Math.min(WIDTH, Math.max(0, s.y))}
              cy={Math.min(SHOT_DEPTH - 0.5, Math.max(0.5, LENGTH - s.x))}
              r={0.7 + Math.sqrt(Math.max(s.xg, 0.01)) * 2.4}
              className={`shot shot-${s.outcome} ${hover === i ? 'is-hover' : ''}`}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
            >
              <title>
                {`${OUTCOMES[s.outcome]} · ${formatNumber(s.xg, 2)} xG · ${s.minute ?? '?'}′ · ${shortDate(s.date)}`}
              </title>
            </circle>
          ))}
        </HalfPitch>
        {shown && (
          <div className="viz-tooltip is-static">
            <strong>{OUTCOMES[shown.outcome]}</strong>
            <span>
              {formatNumber(shown.xg, 2)} xG · {shown.minute ?? '?'}′ ·{' '}
              {shortDate(shown.date)}
            </span>
          </div>
        )}
      </div>
      <div className="viz-legend">
        {(['goal', 'on_target', 'off_target', 'blocked'] as const).map((key) => (
          <span key={key}>
            <i className={`lg-shot shot-${key}`} /> {OUTCOMES[key]}
          </span>
        ))}
        <span>Taille du rond : xG du tir</span>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ réseau de passes */

const lastName = (name: string) => {
  const parts = name.split(' ')
  return parts.length > 1 ? parts.slice(1).join(' ') : name
}

export function PassNetwork({ data }: { data: PassNetworkData }) {
  const [focus, setFocus] = useState<string | null>(null)
  if (!data.nodes.length)
    return <p className="portrait-hint">Réseau de passes indisponible pour ce club.</p>
  const byId = new Map(data.nodes.map((n) => [n.id, n]))
  const maxPasses = Math.max(...data.edges.map((e) => e.passes), 1)
  const maxNode = Math.max(...data.nodes.map((n) => n.passes), 1)
  const edges = data.edges.filter((e) => e.passes >= Math.max(2, maxPasses * 0.18))
  return (
    <div className="pass-network">
      <svg
        viewBox={`-3 -3 ${LENGTH + 6} ${WIDTH + 6}`}
        className="pitch-svg"
        role="img"
        aria-label="Réseau de passes moyen du club"
        onMouseLeave={() => setFocus(null)}
      >
        <rect x={0} y={0} width={LENGTH} height={WIDTH} className="pitch-turf" />
        <g className="pitch-lines">
          <rect x={0} y={0} width={LENGTH} height={WIDTH} />
          <line x1={LENGTH / 2} y1={0} x2={LENGTH / 2} y2={WIDTH} />
          <circle cx={LENGTH / 2} cy={WIDTH / 2} r={9.15} />
          <rect x={0} y={13.84} width={16.5} height={40.32} />
          <rect x={LENGTH - 16.5} y={13.84} width={16.5} height={40.32} />
          <rect x={0} y={24.84} width={5.5} height={18.32} />
          <rect x={LENGTH - 5.5} y={24.84} width={5.5} height={18.32} />
        </g>
        <g>
          {edges.map((e) => {
            const a = byId.get(e.a)
            const b = byId.get(e.b)
            if (!a || !b) return null
            const lit = !focus || focus === e.a || focus === e.b
            return (
              <line
                key={`${e.a}-${e.b}`}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                className={`net-edge ${lit ? '' : 'is-dim'}`}
                strokeWidth={0.4 + (e.passes / maxPasses) * 2.2}
              >
                <title>{`${a.name} ↔ ${b.name} : ${formatNumber(e.passes, 1)} passes par match`}</title>
              </line>
            )
          })}
        </g>
        {data.nodes.map((n) => {
          const r = 2 + (n.passes / maxNode) * 2.6
          const lit = !focus || focus === n.id
          return (
            <g
              key={n.id}
              className={`net-node ${lit ? '' : 'is-dim'}`}
              onMouseEnter={() => setFocus(n.id)}
              tabIndex={0}
              onFocus={() => setFocus(n.id)}
            >
              <circle cx={n.x} cy={n.y} r={r} />
              <text x={n.x} y={n.y + 1} className="net-shirt" textAnchor="middle">
                {n.shirt ?? ''}
              </text>
              {focus === n.id && (
                <text x={n.x} y={n.y + r + 3.2} className="net-name" textAnchor="middle">
                  {lastName(n.name)}
                </text>
              )}
              <title>{`${n.name} : ${formatNumber(n.passes, 1)} passes par match (${n.matches} matchs)`}</title>
            </g>
          )
        })}
        <g className="pitch-direction">
          <line
            x1={LENGTH / 2 - 8}
            y1={WIDTH + 1.6}
            x2={LENGTH / 2 + 8}
            y2={WIDTH + 1.6}
          />
          <path d={`M ${LENGTH / 2 + 8} ${WIDTH + 1.6} l -1.6 -1 v 2 z`} />
        </g>
      </svg>
      <ul className="net-roster" aria-label="Joueurs du réseau">
        {[...data.nodes]
          .sort((a, b) => a.x - b.x)
          .map((n) => (
            <li
              key={n.id}
              className={focus === n.id ? 'is-on' : ''}
              onMouseEnter={() => setFocus(n.id)}
              onMouseLeave={() => setFocus(null)}
            >
              <b>{n.shirt ?? '·'}</b> {n.name}
            </li>
          ))}
      </ul>
      <div className="viz-legend">
        <span>
          Position moyenne des onze joueurs les plus utilisés ({data.matches} matchs)
        </span>
        <span>Épaisseur du trait : passes échangées par match</span>
        <span>Sens du jeu : vers la droite</span>
      </div>
    </div>
  )
}
