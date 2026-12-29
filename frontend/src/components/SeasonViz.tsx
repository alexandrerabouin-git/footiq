import { useMemo, useState } from 'react'
import { formatNumber } from '../format'
import { matchUrl, onInternalLink } from '../routing'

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
  xg: number | null
  xa: number | null
  goals: number | null
  assists: number | null
  /** Note FootIQ du match, sur 10 (absente sous 30 minutes). */
  rating: number | null
  /** Joueurs de référence de la note : le poste tenu ce jour-là, au pluriel. */
  rating_role: string | null
  /** Poste tenu ce jour-là d'après la composition (« Ailier droit », « Entré (milieu) »). */
  position: string | null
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

const RECENT = 5 // « en ce moment » : les 5 derniers matchs

type Trend = 'up' | 'down' | 'flat'

const mean = (xs: number[]) =>
  xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0)
const contributions = (m: FormMatch) => (m.goals ?? 0) + (m.assists ?? 0)
const danger = (m: FormMatch) => (m.xg ?? 0) + (m.xa ?? 0)

/** Niveau d'une note FootIQ (6,5 = match moyen au poste). */
function ratingLevel(r: number | null) {
  if (r === null) return 'none'
  if (r >= 8) return 'top'
  if (r >= 7.2) return 'good'
  if (r >= 6) return 'mid'
  if (r >= 5.2) return 'low'
  return 'bad'
}
const per90 = (total: number, minutes: number) =>
  minutes > 0 ? (total * 90) / minutes : null

/** Sens de l'écart entre la période récente et la saison (`tolerance` : écart neutre). */
function trendOf(recent: number | null, season: number | null, tolerance: number): Trend {
  if (recent === null || season === null) return 'flat'
  if (recent - season > tolerance) return 'up'
  if (season - recent > tolerance) return 'down'
  return 'flat'
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`

function contributionText(m: FormMatch) {
  const parts = []
  if ((m.goals ?? 0) > 0) parts.push(plural(m.goals ?? 0, 'but'))
  if ((m.assists ?? 0) > 0)
    parts.push(plural(m.assists ?? 0, 'passe déc.', 'passes déc.'))
  return parts.join(', ')
}

function FormSummary({ form }: { form: FormMatch[] }) {
  const recent = form.slice(-RECENT)
  const minutes = (ms: FormMatch[]) => sum(ms.map((m) => m.minutes ?? 0))
  const seasonGA = per90(sum(form.map(contributions)), minutes(form))
  const recentGA = per90(sum(recent.map(contributions)), minutes(recent))
  const seasonDanger = per90(sum(form.map(danger)), minutes(form))
  const recentDanger = per90(sum(recent.map(danger)), minutes(recent))
  const seasonMinutes = mean(form.map((m) => m.minutes ?? 0))
  const recentMinutes = mean(recent.map((m) => m.minutes ?? 0))
  const recentGoals = sum(recent.map((m) => m.goals ?? 0))
  const recentAssists = sum(recent.map((m) => m.assists ?? 0))

  // Verdict : le danger créé (xG + xA par 90 min) sur les derniers matchs face à la saison
  const verdict = trendOf(recentDanger, seasonDanger, (seasonDanger ?? 0) * 0.25)
  const VERDICT = {
    up: { label: 'En forme', icon: '▲' },
    flat: { label: 'Stable', icon: '●' },
    down: { label: 'En baisse', icon: '▼' },
  }[verdict]

  const tiles = [
    {
      label: 'Buts + passes / 90',
      recent: recentGA,
      season: seasonGA,
      digits: 2,
      trend: trendOf(recentGA, seasonGA, Math.max(0.1, (seasonGA ?? 0) * 0.25)),
    },
    {
      label: 'xG + xA / 90',
      recent: recentDanger,
      season: seasonDanger,
      digits: 2,
      trend: trendOf(
        recentDanger,
        seasonDanger,
        Math.max(0.05, (seasonDanger ?? 0) * 0.2),
      ),
    },
    {
      label: 'Minutes par match',
      recent: recentMinutes,
      season: seasonMinutes,
      digits: 0,
      trend: trendOf(recentMinutes, seasonMinutes, 10),
    },
  ].filter((t) => t.season !== null)

  const scoring = [
    recentGoals > 0 && plural(recentGoals, 'but'),
    recentAssists > 0 && plural(recentAssists, 'passe décisive', 'passes décisives'),
  ].filter(Boolean)

  return (
    <div className="form-summary">
      <div className="form-verdict-row">
        <span className={`form-verdict is-${verdict}`}>
          <span aria-hidden="true">{VERDICT.icon}</span> {VERDICT.label}
        </span>
        <p>
          {recent.length > 1
            ? `Sur ses ${recent.length} derniers matchs`
            : 'Sur son dernier match'}
          {scoring.length > 0 ? (
            <>, {scoring.join(' et ')}.</>
          ) : (
            <>, aucun but ni passe décisive.</>
          )}
        </p>
      </div>
      <p className="form-compare">
        {tiles.map((t) => (
          <span key={t.label}>
            {t.label} :{' '}
            <strong>{t.recent === null ? '—' : formatNumber(t.recent, t.digits)}</strong>
            <span className={`form-delta is-${t.trend}`} aria-hidden="true">
              {t.trend === 'up' ? ' ▲' : t.trend === 'down' ? ' ▼' : ''}
            </span>{' '}
            <small>(saison {formatNumber(t.season ?? 0, t.digits)})</small>
          </span>
        ))}
      </p>
    </div>
  )
}

function FormFacts({ form }: { form: FormMatch[] }) {
  // Meilleur match : la meilleure note FootIQ ; à égalité (ou sans note), le plus de danger
  // créé (xG + xA), puis le plus décisif
  const best = form.reduce<FormMatch | null>((top, m) => {
    if (!top) return m
    const r = (m.rating ?? -1) - (top.rating ?? -1)
    const d = danger(m) - danger(top)
    return r > 0 ||
      (r === 0 && (d > 0 || (d === 0 && contributions(m) > contributions(top))))
      ? m
      : top
  }, null)
  let streak = 0
  for (let i = form.length - 1; i >= 0 && contributions(form[i]) > 0; i--) streak++
  let drought = 0
  for (let i = form.length - 1; i >= 0 && contributions(form[i]) === 0; i--) drought++
  const scorer = form.some((m) => contributions(m) > 0)
  const facts = []
  if (best && best.rating !== null && best.rating !== undefined) {
    const extra = [contributionText(best), `${formatNumber(danger(best), 2)} xG + xA`]
      .filter(Boolean)
      .join(', ')
    facts.push(
      <li key="best">
        Meilleur match : <strong>{formatNumber(best.rating, 1)}</strong>{' '}
        {best.home ? 'contre' : 'à'} {best.opponent} ({extra}), le {shortDate(best.date)}
      </li>,
    )
  } else if (best && (danger(best) > 0 || contributions(best) > 0)) {
    const extra = contributionText(best)
    facts.push(
      <li key="best">
        Meilleur match : <strong>{formatNumber(danger(best), 2)}</strong> xG + xA{' '}
        {best.home ? 'contre' : 'à'} {best.opponent}
        {extra && ` (${extra})`}, le {shortDate(best.date)}
      </li>,
    )
  }
  if (streak >= 2)
    facts.push(
      <li key="streak">
        Série en cours : décisif sur <strong>{streak} matchs</strong> de suite
      </li>,
    )
  else if (scorer && drought >= 3)
    facts.push(
      <li key="drought">
        Ni but ni passe décisive depuis <strong>{drought} matchs</strong>
      </li>,
    )
  return facts.length ? <ul className="form-facts">{facts}</ul> : null
}

/* Ballon : pentagone central, cinq morceaux sur le bord, coutures entre les deux. */
const polar = (r: number, deg: number) => {
  const a = (deg * Math.PI) / 180
  return `${(12 + r * Math.cos(a)).toFixed(2)},${(12 + r * Math.sin(a)).toFixed(2)}`
}
const BALL = {
  center: [0, 1, 2, 3, 4].map((k) => polar(4, -90 + 72 * k)).join(' '),
  patches: [0, 1, 2, 3, 4].map((k) => {
    const a = -54 + 72 * k
    return [
      polar(10.6, a - 17),
      polar(10.6, a + 17),
      polar(7.6, a + 11),
      polar(6.6, a),
      polar(7.6, a - 11),
    ].join(' ')
  }),
  seams: [0, 1, 2, 3, 4]
    .map((k) => {
      const a = -90 + 72 * k
      return `M${polar(4, a)} L${polar(6.9, a)}`
    })
    .join(' '),
}

/** Ballon de football (un par but). */
export function BallIcon() {
  return (
    <svg viewBox="0 0 24 24" className="form-icon form-icon-ball" aria-hidden="true">
      <circle cx="12" cy="12" r="10.6" className="ball-skin" />
      <polygon points={BALL.center} className="ball-patch" />
      {BALL.patches.map((points) => (
        <polygon key={points} points={points} className="ball-patch" />
      ))}
      <path d={BALL.seams} className="ball-seam" />
      <circle cx="12" cy="12" r="10.6" className="ball-outline" />
    </svg>
  )
}

/** Cible (une par passe décisive). */
export function TargetIcon() {
  return (
    <svg viewBox="0 0 24 24" className="form-icon form-icon-target" aria-hidden="true">
      <circle cx="12" cy="12" r="10.5" className="target-ring" />
      <circle cx="12" cy="12" r="6.5" className="target-ring" />
      <circle cx="12" cy="12" r="2.6" className="target-dot" />
    </svg>
  )
}

/** Une icône par but ou passe ; au-delà de 3, l'icône suivie du nombre. */
function Icons({ count, kind }: { count: number; kind: 'goal' | 'assist' }) {
  if (count <= 0) return null
  const Icon = kind === 'goal' ? BallIcon : TargetIcon
  const label =
    kind === 'goal'
      ? plural(count, 'but')
      : plural(count, 'passe décisive', 'passes décisives')
  return (
    <span className={`form-icons is-${kind}`} title={label} aria-label={label} role="img">
      {count > 3 ? (
        <>
          <Icon />
          <small>×{count}</small>
        </>
      ) : (
        Array.from({ length: count }, (_, i) => <Icon key={i} />)
      )}
    </span>
  )
}

/** Note FootIQ du match ; « — » sous 30 minutes. */
export function RatingBadge({
  rating,
  role,
}: {
  rating: number | null
  role: string | null
}) {
  const has = rating !== null && rating !== undefined
  const title = has
    ? `Note FootIQ ${formatNumber(rating, 1)} sur 10${role ? `, face aux ${role}` : ''}`
    : 'Pas de note sous 30 minutes de jeu'
  return (
    <span className={`form-rating lv-${ratingLevel(has ? rating : null)}`} title={title}>
      {has ? formatNumber(rating, 1) : '—'}
    </span>
  )
}

function MatchRow({ m, playerId }: { m: FormMatch; playerId?: string }) {
  const goals = m.goals ?? 0
  const assists = m.assists ?? 0
  return (
    <li>
      <a
        className="form-row has-rating"
        href={matchUrl(m.match_id, playerId)}
        onClick={(event) => onInternalLink(event, matchUrl(m.match_id, playerId))}
        title="Voir le détail du match"
      >
        <span className="form-row-date">{shortDate(m.date)}</span>
        <span className="form-row-opponent">
          <small>{m.home ? 'vs' : 'à'}</small>
          {m.opponent_image_url && (
            <img src={m.opponent_image_url} alt="" loading="lazy" />
          )}
          <span>{m.opponent ?? '?'}</span>
        </span>
        <span className="form-row-score">
          {m.score ?? '–'}
          <b className={`form-res r-${m.result ?? 'none'}`}>
            {m.result ? RESULT_LABEL[m.result] : '–'}
          </b>
        </span>
        <RatingBadge rating={m.rating} role={m.rating_role} />
        <span className="form-row-detail">
          <Icons count={goals} kind="goal" />
          <Icons count={assists} kind="assist" />
          <small className="form-minutes-played">
            {formatNumber(m.minutes ?? 0, 0)}′
          </small>
          {m.position && <small className="form-position">{m.position}</small>}
        </span>
      </a>
    </li>
  )
}

export function FormChart({ form, playerId }: { form: FormMatch[]; playerId?: string }) {
  const [all, setAll] = useState(false)
  const latestFirst = [...form].reverse()
  const shown = all ? latestFirst : latestFirst.slice(0, RECENT)
  return (
    <div className="form-chart">
      <FormSummary form={form} />
      <div className="form-list-head">
        <h4>{all ? 'Toute la saison' : `${RECENT} derniers matchs`}</h4>
      </div>
      <ol className="form-list">
        {shown.map((m) => (
          <MatchRow key={m.match_id} m={m} playerId={playerId} />
        ))}
      </ol>
      {form.length > RECENT && (
        <button
          type="button"
          className="form-more"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all
            ? 'Revenir aux 5 derniers matchs ▴'
            : `Voir toute la saison (${form.length} matchs) ▾`}
        </button>
      )}
      <FormFacts form={form} />
    </div>
  )
}

/* ------------------------------------------------------------------ forme d'un club */

export type ClubFormMatch = {
  match_id: string
  date: string
  home: boolean
  opponent: string | null
  opponent_image_url: string | null
  scored: number | null
  conceded: number | null
  result: 'W' | 'D' | 'L' | null
  xg_for: number | null
  xg_against: number | null
}

const POINTS = { W: 3, D: 1, L: 0 } as const

function ClubFormSummary({ form }: { form: ClubFormMatch[] }) {
  const played = form.filter((m) => m.result !== null)
  const recent = played.slice(-RECENT)
  const points = (ms: ClubFormMatch[]) =>
    sum(ms.map((m) => (m.result ? POINTS[m.result] : 0)))
  const perMatch = (ms: ClubFormMatch[], f: (m: ClubFormMatch) => number | null) => {
    const xs = ms.map(f).filter((v): v is number => v !== null)
    return mean(xs)
  }
  const seasonPpm = played.length ? points(played) / played.length : null
  const recentPpm = recent.length ? points(recent) / recent.length : null
  const verdict = trendOf(recentPpm, seasonPpm, 0.35)
  const VERDICT = {
    up: { label: 'En forme', icon: '▲' },
    flat: { label: 'Stable', icon: '●' },
    down: { label: 'En baisse', icon: '▼' },
  }[verdict]
  const count = (r: 'W' | 'D' | 'L') => recent.filter((m) => m.result === r).length
  const compare = [
    {
      label: 'Buts marqués / match',
      f: (m: ClubFormMatch) => m.scored,
      digits: 2,
      better: 1,
    },
    {
      label: 'Buts encaissés / match',
      f: (m: ClubFormMatch) => m.conceded,
      digits: 2,
      better: -1,
    },
    { label: 'xG pour / match', f: (m: ClubFormMatch) => m.xg_for, digits: 2, better: 1 },
    {
      label: 'xG contre / match',
      f: (m: ClubFormMatch) => m.xg_against,
      digits: 2,
      better: -1,
    },
  ]
    .map((c) => ({ ...c, recent: perMatch(recent, c.f), season: perMatch(played, c.f) }))
    .filter((c) => c.season !== null)
  return (
    <div className="form-summary">
      <div className="form-verdict-row">
        <span className={`form-verdict is-${verdict}`}>
          <span aria-hidden="true">{VERDICT.icon}</span> {VERDICT.label}
        </span>
        <p>
          Sur ses {recent.length} derniers matchs :{' '}
          <strong>{plural(points(recent), 'point')}</strong> ({count('W')} V, {count('D')}{' '}
          N, {count('L')} D), soit <strong>{formatNumber(recentPpm ?? 0, 2)}</strong> par
          match ({formatNumber(seasonPpm ?? 0, 2)} sur la saison).
        </p>
      </div>
      <p className="form-compare">
        {compare.map((c) => {
          const trend = trendOf(
            c.recent,
            c.season,
            Math.max(0.15, (c.season ?? 0) * 0.15),
          )
          // pour les buts encaissés, une hausse est une mauvaise nouvelle
          const good =
            trend === 'flat' ? 'flat' : (trend === 'up') === c.better > 0 ? 'up' : 'down'
          return (
            <span key={c.label}>
              {c.label} :{' '}
              <strong>
                {c.recent === null ? '—' : formatNumber(c.recent, c.digits)}
              </strong>
              <span className={`form-delta is-${good}`} aria-hidden="true">
                {trend === 'up' ? ' ▲' : trend === 'down' ? ' ▼' : ''}
              </span>{' '}
              <small>(saison {formatNumber(c.season ?? 0, c.digits)})</small>
            </span>
          )
        })}
      </p>
    </div>
  )
}

function ClubMatchRow({ m }: { m: ClubFormMatch }) {
  return (
    <li>
      <a
        className="form-row is-club"
        href={matchUrl(m.match_id)}
        onClick={(event) => onInternalLink(event, matchUrl(m.match_id))}
        title="Voir le détail du match"
      >
        <span className="form-row-date">{shortDate(m.date)}</span>
        <span className="form-row-opponent">
          <small>{m.home ? 'vs' : 'à'}</small>
          {m.opponent_image_url && (
            <img src={m.opponent_image_url} alt="" loading="lazy" />
          )}
          <span>{m.opponent ?? '?'}</span>
        </span>
        <span className="form-row-score">
          {m.scored === null ? '–' : `${m.scored}-${m.conceded}`}
          <b className={`form-res r-${m.result ?? 'none'}`}>
            {m.result ? RESULT_LABEL[m.result] : '–'}
          </b>
        </span>
        <span
          className="form-row-detail"
          title="Expected goals pour et contre sur le match"
        >
          {m.xg_for !== null && m.xg_against !== null && (
            <small>
              xG <strong className="form-xg">{formatNumber(m.xg_for, 2)}</strong> –{' '}
              {formatNumber(m.xg_against, 2)}
            </small>
          )}
        </span>
      </a>
    </li>
  )
}

function ClubFormFacts({ form }: { form: ClubFormMatch[] }) {
  const played = form.filter((m) => m.result !== null)
  const streak = (test: (m: ClubFormMatch) => boolean) => {
    let n = 0
    for (let i = played.length - 1; i >= 0 && test(played[i]); i--) n++
    return n
  }
  const wins = streak((m) => m.result === 'W')
  const unbeaten = streak((m) => m.result !== 'L')
  const winless = streak((m) => m.result !== 'W')
  // plus large écart ; à écart égal, le match où le club a marqué le plus
  const margin = (m: ClubFormMatch) => (m.scored ?? 0) - (m.conceded ?? 0)
  const best = played.reduce<ClubFormMatch | null>(
    (top, m) =>
      !top ||
      margin(m) > margin(top) ||
      (margin(m) === margin(top) && (m.scored ?? 0) > (top.scored ?? 0))
        ? m
        : top,
    null,
  )
  const facts = []
  if (wins >= 2)
    facts.push(
      <li key="w">
        Série en cours : <strong>{wins} victoires</strong> de suite
      </li>,
    )
  else if (unbeaten >= 3)
    facts.push(
      <li key="u">
        Invaincu depuis <strong>{unbeaten} matchs</strong>
      </li>,
    )
  else if (winless >= 3)
    facts.push(
      <li key="l">
        Sans victoire depuis <strong>{winless} matchs</strong>
      </li>,
    )
  if (best && best.result === 'W')
    facts.push(
      <li key="b">
        Plus large victoire :{' '}
        <strong>
          {best.scored}-{best.conceded}
        </strong>{' '}
        {best.home ? 'contre' : 'à'} {best.opponent}, le {shortDate(best.date)}
      </li>,
    )
  return facts.length ? <ul className="form-facts">{facts}</ul> : null
}

export function ClubFormChart({ form }: { form: ClubFormMatch[] }) {
  const [all, setAll] = useState(false)
  const latestFirst = [...form].reverse()
  const shown = all ? latestFirst : latestFirst.slice(0, RECENT)
  return (
    <div className="form-chart">
      <ClubFormSummary form={form} />
      <div className="form-list-head">
        <h4>{all ? 'Toute la saison' : `${RECENT} derniers matchs`}</h4>
      </div>
      <ol className="form-list">
        {shown.map((m) => (
          <ClubMatchRow key={m.match_id} m={m} />
        ))}
      </ol>
      {form.length > RECENT && (
        <button
          type="button"
          className="form-more"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all
            ? 'Revenir aux 5 derniers matchs ▴'
            : `Voir toute la saison (${form.length} matchs) ▾`}
        </button>
      )}
      <ClubFormFacts form={form} />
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

/** Écarte les cercles qui se chevauchent (positions moyennes presque confondues) :
 *  chaque paire trop proche est repoussée le long de l'axe qui les relie, juste assez
 *  pour que les cercles ne se touchent plus, en restant dans le terrain. */
function spreadNodes<T extends { id: string; x: number; y: number; r: number }>(
  nodes: T[],
): T[] {
  const out = nodes.map((n) => ({ ...n }))
  for (let round = 0; round < 40; round += 1) {
    let moved = false
    for (let i = 0; i < out.length; i += 1) {
      for (let j = i + 1; j < out.length; j += 1) {
        const a = out[i]
        const b = out[j]
        let dx = b.x - a.x
        let dy = b.y - a.y
        let d = Math.hypot(dx, dy)
        const need = a.r + b.r + 0.8
        if (d >= need) continue
        if (d < 0.01) {
          // même point : on les sépare dans la largeur
          dx = 0
          dy = 1
          d = 1
        }
        const push = (need - d) / 2
        a.x -= (dx / d) * push
        a.y -= (dy / d) * push
        b.x += (dx / d) * push
        b.y += (dy / d) * push
        moved = true
      }
    }
    for (const n of out) {
      n.x = Math.min(LENGTH - n.r, Math.max(n.r, n.x))
      n.y = Math.min(WIDTH - n.r, Math.max(n.r, n.y))
    }
    if (!moved) break
  }
  return out
}

export function PassNetwork({ data }: { data: PassNetworkData }) {
  const [focus, setFocus] = useState<string | null>(null)
  if (!data.nodes.length)
    return <p className="portrait-hint">Réseau de passes indisponible pour ce club.</p>
  const maxPasses = Math.max(...data.edges.map((e) => e.passes), 1)
  const maxNode = Math.max(...data.nodes.map((n) => n.passes), 1)
  const nodes = spreadNodes(
    data.nodes.map((n) => ({ ...n, r: 2 + (n.passes / maxNode) * 2.6 })),
  )
  const byId = new Map(nodes.map((n) => [n.id, n]))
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
        {nodes.map((n) => {
          const r = n.r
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
