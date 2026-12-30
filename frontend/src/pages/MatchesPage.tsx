import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { preload, urls, useApi } from '../api'
import type { OpenPortrait } from '../components/Portrait'
import { BallIcon, RatingBadge, TargetIcon } from '../components/SeasonViz'
import { Crest, PitchLines } from '../components/ui'
import { formatNumber, initials } from '../format'
import { matchUrl } from '../routing'
import { tierOf, type Tier } from '../tiers'
import type { League } from '../types'

/* ------------------------------------------------------------------ données */

type TeamRef = { id: string; name: string; image_url: string | null }

type MatchItem = {
  id: string
  date: string
  time_utc: string | null
  round: string | null
  home: TeamRef | null
  away: TeamRef | null
  score_home: number | null
  score_away: number | null
}

type MatchList = { league: string; league_name: string; matches: MatchItem[] }

type LineupPlayer = {
  id: string
  name: string
  shirt: string | null
  captain: boolean
  x: number | null
  y: number | null
  started: boolean
  played: boolean
  minutes: number
  rating: number | null
  goals: number
  assists: number
  card: 'yellow' | 'red' | null
  sub_in: number | null
  sub_out: number | null
  image_url: string | null
  in_app: boolean
}

type Side = {
  team: TeamRef | null
  formation: string | null
  coach: string | null
  confirmed: boolean
  starters: LineupPlayer[]
  subs: LineupPlayer[]
}

type MatchEvent = {
  type: 'goal' | 'yellowcard' | 'redcard' | 'substitution'
  minute: number | null
  added: number
  side: 'home' | 'away'
  player: string | null
  player_id: string | null
  penalty?: boolean
  own_goal?: boolean
  score?: string | null
  assist?: string
  player_in?: string | null
  player_in_id?: string | null
}

type TeamStat = {
  key: string
  label: string
  unit: 'percent' | 'decimal' | 'km' | null
  home: number | null
  away: number | null
  home_text: string | null
  away_text: string | null
}

type PlayerStat = {
  key: string
  label: string
  value: number
  total: number | null
  unit: 'percent' | null
}

type PlayerDetail = {
  id: string
  name: string
  side: 'home' | 'away'
  image_url: string | null
  position: string | null
  /** Poste tenu sur ce match, d'après la composition. */
  match_position: string | null
  in_app: boolean
  minutes: number
  rating: number | null
  rating_role: string | null
  themes: { label: string; stats: PlayerStat[] }[]
}

type MatchDetail = {
  id: string
  date: string
  time_utc: string | null
  round: string | null
  league: string
  league_name: string
  tier: Tier
  stadium: string | null
  referee: string | null
  score_home: number | null
  score_away: number | null
  home: Side
  away: Side
  events: MatchEvent[]
  /** Des buts manquent dans les événements du fournisseur. */
  events_incomplete: boolean
  team_stats: TeamStat[]
  players: Record<string, PlayerDetail>
}

/* ------------------------------------------------------------------ outils */

const longDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  })

const shortDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })

const kickoff = (utc: string | null) =>
  utc
    ? new Date(utc).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
    : null

const lastName = (name: string) => {
  const parts = name.trim().split(/\s+/)
  return parts.length > 1 ? parts.slice(1).join(' ') : name
}

const minuteText = (e: { minute: number | null; added: number }) =>
  e.minute === null ? '' : `${e.minute}${e.added ? `+${e.added}` : ''}′`

function statValue(s: PlayerStat) {
  if (s.unit === 'percent') return `${formatNumber(s.value, 0)} %`
  const value = formatNumber(s.value, Number.isInteger(s.value) ? 0 : 2)
  return s.total !== null ? `${value}/${formatNumber(s.total, 0)}` : value
}

function teamStatText(s: TeamStat, side: 'home' | 'away') {
  const v = s[side]
  if (v === null) return '—'
  if (s.unit === 'percent') return `${formatNumber(v, 0)} %`
  if (s.unit === 'km') return `${formatNumber(v, 1)} km`
  if (s.unit === 'decimal') return formatNumber(v, 2)
  // « 652 (91%) » : on garde la précision fournie
  const text = s[`${side}_text`]
  return text && /\(/.test(text) ? text.replace('%)', ' %)') : formatNumber(v, 0)
}

/** Petit écran : terrain vertical, les deux équipes face à face de bas en haut. */
function useNarrow() {
  return useSyncExternalStore(
    (notify) => {
      const list = window.matchMedia('(max-width: 640px)')
      list.addEventListener('change', notify)
      return () => list.removeEventListener('change', notify)
    },
    () => window.matchMedia('(max-width: 640px)').matches,
  )
}

/* ------------------------------------------------------------------ page */

export function MatchesPage({
  tier,
  leagues,
  matchId,
  player,
  onMatch,
  onPlayer,
  onOpen,
}: {
  tier: Tier
  leagues: League[]
  matchId?: string
  player?: string
  onMatch: (id?: string, player?: string) => void
  onPlayer: (player?: string) => void
  onOpen: OpenPortrait
}) {
  if (matchId)
    return (
      <MatchView
        id={matchId}
        player={player}
        onPlayer={onPlayer}
        onBack={() => onMatch(undefined)}
        onOpen={onOpen}
      />
    )
  return <MatchListView tier={tier} leagues={leagues} onMatch={(id) => onMatch(id)} />
}

/* ------------------------------------------------------------------ liste */

function MatchListView({
  tier,
  leagues,
  onMatch,
}: {
  tier: Tier
  leagues: League[]
  onMatch: (id: string) => void
}) {
  const [chosen, setChosen] = useState<Record<string, string>>({})
  const [team, setTeam] = useState('')
  const league = chosen[tier] ?? leagues[0]?.key
  const list = useApi<MatchList>(league ? urls.matches(league) : null)

  const teams = useMemo(() => {
    const all = new Map<string, TeamRef>()
    for (const m of list.data?.matches ?? [])
      for (const t of [m.home, m.away]) if (t) all.set(t.id, t)
    return [...all.values()].sort((a, b) => a.name.localeCompare(b.name, 'fr'))
  }, [list.data])

  const rounds = useMemo(() => {
    const shown = (list.data?.matches ?? []).filter(
      (m) => !team || m.home?.id === team || m.away?.id === team,
    )
    // une journée = un bloc, même si un match reporté s'est joué plus tard ; les blocs
    // suivent leur match le plus récent
    const groups: { key: string; title: string; matches: MatchItem[] }[] = []
    const byKey = new Map<string, (typeof groups)[number]>()
    for (const m of shown) {
      const key = m.round ?? m.date
      const found = byKey.get(key)
      if (found) found.matches.push(m)
      else {
        const group = {
          key,
          title:
            m.round && /^\d+$/.test(m.round)
              ? `Journée ${m.round}`
              : (m.round ?? longDate(m.date)),
          matches: [m],
        }
        byKey.set(key, group)
        groups.push(group)
      }
    }
    return groups
  }, [list.data, team])

  return (
    <div className="matches-page">
      <div className="matches-filters" role="group" aria-label="Choix du championnat">
        <div className="matches-leagues">
          {leagues.map((l) => (
            <button
              key={l.key}
              type="button"
              aria-pressed={l.key === league}
              onClick={() => {
                setChosen((all) => ({ ...all, [tier]: l.key }))
                setTeam('')
              }}
            >
              {l.name}
            </button>
          ))}
        </div>
        <label className="matches-team">
          <span>Club</span>
          <select value={team} onChange={(event) => setTeam(event.target.value)}>
            <option value="">Tous les clubs</option>
            {teams.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      {list.error && (
        <p className="message-panel error-panel" role="alert">
          {list.error}
        </p>
      )}
      {list.loading && <p className="matches-empty">Chargement des matchs…</p>}
      {list.data && rounds.length === 0 && (
        <p className="matches-empty">
          Aucun match joué pour l’instant {tierOf(tier).of}.
        </p>
      )}

      {rounds.map((round) => (
        <section key={round.key} className="matches-round">
          <h2>{round.title}</h2>
          <ul>
            {round.matches.map((m) => (
              <li key={m.id}>
                <a
                  className="match-line"
                  href={matchUrl(m.id)}
                  onClick={(event) => {
                    if (event.button !== 0 || event.ctrlKey || event.metaKey) return
                    event.preventDefault()
                    onMatch(m.id)
                  }}
                >
                  <span className="match-line-date">
                    {shortDate(m.date)}
                    {kickoff(m.time_utc) && <small>{kickoff(m.time_utc)}</small>}
                  </span>
                  <span className="match-line-team is-home">
                    <span>{m.home?.name ?? '?'}</span>
                    <Crest
                      className="match-crest"
                      imageUrl={m.home?.image_url}
                      fallback={initials(m.home?.name ?? '?')}
                    />
                  </span>
                  <strong className="match-line-score">
                    {m.score_home ?? '–'} - {m.score_away ?? '–'}
                  </strong>
                  <span className="match-line-team is-away">
                    <Crest
                      className="match-crest"
                      imageUrl={m.away?.image_url}
                      fallback={initials(m.away?.name ?? '?')}
                    />
                    <span>{m.away?.name ?? '?'}</span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ fiche */

function MatchView({
  id,
  player,
  onPlayer,
  onBack,
  onOpen,
}: {
  id: string
  player?: string
  onPlayer: (player?: string) => void
  onBack: () => void
  onOpen: OpenPortrait
}) {
  const { data, error, loading } = useApi<MatchDetail>(urls.match(id))
  const panel = useRef<HTMLDivElement>(null)
  const selected = player && data ? data.players[player] : undefined

  // sur petit écran, le détail du joueur est sous le terrain : on l'amène à l'écran
  useEffect(() => {
    if (selected && panel.current && window.matchMedia('(max-width: 900px)').matches)
      panel.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [selected])

  if (error)
    return (
      <div className="match-view">
        <button type="button" className="match-back" onClick={onBack}>
          ← Tous les matchs
        </button>
        <p className="message-panel error-panel" role="alert">
          {error === 'Match not found.' ? 'Ce match est introuvable.' : error}
        </p>
      </div>
    )
  if (loading || !data) return <p className="matches-empty">Chargement du match…</p>

  const select = (pid: string) => onPlayer(pid === player ? undefined : pid)

  return (
    <div className="match-view">
      <button type="button" className="match-back" onClick={onBack}>
        ← Tous les matchs
      </button>
      <MatchHeader m={data} />
      <Timeline m={data} />

      <section className="match-block">
        <div className="match-block-head">
          <h2>Compositions</h2>
          <p>Clique sur un joueur pour voir son match en détail.</p>
        </div>
        <div className={`match-lineups ${selected ? 'has-panel' : ''}`}>
          <div className="match-lineups-main">
            <LineupPitch m={data} selected={player} onSelect={select} />
            <div className="match-benches">
              {(['home', 'away'] as const).map((side) => (
                <Bench key={side} side={data[side]} selected={player} onSelect={select} />
              ))}
            </div>
          </div>
          {selected && (
            <div ref={panel} className="match-player-slot">
              <PlayerPanel
                p={selected}
                team={data[selected.side].team}
                onClose={() => onPlayer(undefined)}
                onOpen={onOpen}
              />
            </div>
          )}
        </div>
      </section>

      {data.team_stats.length > 0 && <TeamStats m={data} />}
    </div>
  )
}

function MatchHeader({ m }: { m: MatchDetail }) {
  const time = kickoff(m.time_utc)
  return (
    <header className="match-header">
      <p className="match-header-meta">
        {m.league_name}
        {m.round && /^\d+$/.test(m.round)
          ? ` · Journée ${m.round}`
          : m.round
            ? ` · ${m.round}`
            : ''}
      </p>
      <div className="match-header-score">
        {(['home', 'away'] as const).map((side) => (
          <div key={side} className={`match-header-team is-${side}`}>
            <Crest
              className="match-header-crest"
              imageUrl={m[side].team?.image_url}
              fallback={initials(m[side].team?.name ?? '?')}
            />
            <strong>{m[side].team?.name}</strong>
            {m[side].formation && <small>{m[side].formation}</small>}
          </div>
        ))}
        <div className="match-header-result" aria-label="Score final">
          <span>{m.score_home ?? '–'}</span>
          <i>-</i>
          <span>{m.score_away ?? '–'}</span>
        </div>
      </div>
      <p className="match-header-info">
        {longDate(m.date)}
        {time && ` · ${time}`}
        {m.stadium && ` · ${m.stadium}`}
        {m.referee && ` · Arbitre : ${m.referee}`}
      </p>
    </header>
  )
}

function EventIcon({ e }: { e: MatchEvent }) {
  if (e.type === 'goal') return <BallIcon />
  if (e.type === 'substitution')
    return (
      <span className="event-sub" aria-hidden="true">
        ⇄
      </span>
    )
  return <span className={`event-card is-${e.type === 'redcard' ? 'red' : 'yellow'}`} />
}

function eventText(e: MatchEvent) {
  if (e.type === 'goal')
    return (
      <>
        <strong>{e.player}</strong>
        {e.penalty && ' (pen.)'}
        {e.own_goal && ' (c.s.c.)'}
        {e.assist && <small> passe de {e.assist}</small>}
      </>
    )
  if (e.type === 'substitution')
    return (
      <>
        <strong className="event-in">{e.player_in}</strong>{' '}
        <small>remplace {e.player}</small>
      </>
    )
  return (
    <>
      <strong>{e.player}</strong>
      <small> {e.type === 'redcard' ? 'carton rouge' : 'carton jaune'}</small>
    </>
  )
}

function Timeline({ m }: { m: MatchDetail }) {
  const [all, setAll] = useState(false)
  const shown = all ? m.events : m.events.filter((e) => e.type !== 'substitution')
  if (m.events.length === 0) return null
  return (
    <section className="match-block">
      <div className="match-block-head">
        <h2>Déroulé du match</h2>
        {m.events.some((e) => e.type === 'substitution') && (
          <label className="match-toggle">
            <input
              type="checkbox"
              checked={all}
              onChange={(e) => setAll(e.target.checked)}
            />
            Afficher les changements
          </label>
        )}
      </div>
      {shown.length === 0 ? (
        <p className="matches-empty">Aucun but ni carton.</p>
      ) : (
        <ol className="match-timeline">
          {shown.map((e, i) => (
            <li key={i} className={`is-${e.side} is-${e.type}`}>
              <span className="event-minute">{minuteText(e)}</span>
              <span className="event-icon">
                <EventIcon e={e} />
              </span>
              <span className="event-text">
                {eventText(e)}
                {e.type === 'goal' && e.score && <b className="event-score">{e.score}</b>}
              </span>
            </li>
          ))}
        </ol>
      )}
      {m.events_incomplete && (
        <p className="match-note">
          Certains buts manquent dans les données du fournisseur : ce déroulé est
          incomplet.
        </p>
      )}
    </section>
  )
}

function PlayerMarks({ p }: { p: LineupPlayer }) {
  return (
    <span className="lineup-marks">
      {Array.from({ length: Math.min(p.goals, 3) }, (_, i) => (
        <BallIcon key={`g${i}`} />
      ))}
      {Array.from({ length: Math.min(p.assists, 3) }, (_, i) => (
        <TargetIcon key={`a${i}`} />
      ))}
      {p.card && (
        <span
          className={`event-card is-${p.card}`}
          title={`Carton ${p.card === 'red' ? 'rouge' : 'jaune'}`}
        />
      )}
      {p.sub_out !== null && (
        <span className="lineup-sub is-out" title={`Remplacé à la ${p.sub_out}e`}>
          ↓{p.sub_out}′
        </span>
      )}
      {p.sub_in !== null && (
        <span className="lineup-sub is-in" title={`Entré à la ${p.sub_in}e`}>
          ↑{p.sub_in}′
        </span>
      )}
    </span>
  )
}

function LineupPitch({
  m,
  selected,
  onSelect,
}: {
  m: MatchDetail
  selected?: string
  onSelect: (id: string) => void
}) {
  const vertical = useNarrow()
  const placed = (['home', 'away'] as const).flatMap((side) =>
    m[side].starters
      .filter((p) => p.x !== null && p.y !== null)
      .map((p) => {
        // x : de son but vers le but adverse (0 à 1) ; y : de sa gauche (0) à sa droite (1).
        // Domicile à gauche (en bas sur petit écran), extérieur en miroir : face à face.
        const depth = (p.x ?? 0) * 50
        const width = (side === 'home' ? (p.y ?? 0.5) : 1 - (p.y ?? 0.5)) * 100
        const along = side === 'home' ? depth : 100 - depth
        const left = vertical ? width : along
        const top = vertical ? 100 - along : width
        return { p, side, left, top }
      }),
  )
  if (placed.length === 0)
    return <p className="matches-empty">Compositions non disponibles pour ce match.</p>
  return (
    <div className="lineup-pitch" role="group" aria-label="Compositions sur le terrain">
      <PitchLines className="lineup-pitch-lines" />
      {placed.map(({ p, side, left, top }) => (
        <button
          key={p.id}
          type="button"
          className={`lineup-player is-${side} ${selected === p.id ? 'is-selected' : ''}`}
          style={{
            left: `${Math.min(Math.max(left, vertical ? 11 : 7), vertical ? 89 : 93)}%`,
            top: `${Math.min(Math.max(top, 6), 94)}%`,
          }}
          onClick={() => onSelect(p.id)}
          aria-pressed={selected === p.id}
          title={`${p.name}${p.rating !== null ? ` · note ${formatNumber(p.rating, 1)}` : ''}`}
        >
          <span className="lineup-shirt">
            {p.shirt ?? ''}
            {p.captain && <i aria-label="capitaine">C</i>}
          </span>
          {p.rating !== null && <RatingBadge rating={p.rating} role={null} />}
          <span className="lineup-name">{lastName(p.name)}</span>
          <PlayerMarks p={p} />
        </button>
      ))}
    </div>
  )
}

function Bench({
  side,
  selected,
  onSelect,
}: {
  side: Side
  selected?: string
  onSelect: (id: string) => void
}) {
  const used = side.subs.filter((p) => p.played)
  const unused = side.subs.filter((p) => !p.played)
  return (
    <div className="match-bench">
      <h3>
        <Crest
          className="match-crest"
          imageUrl={side.team?.image_url}
          fallback={initials(side.team?.name ?? '?')}
        />
        {side.team?.name}
      </h3>
      {side.coach && <p className="match-coach">Entraîneur : {side.coach}</p>}
      <h4>Remplaçants entrés</h4>
      {used.length === 0 ? (
        <p className="matches-empty">Aucun.</p>
      ) : (
        <ul>
          {used.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                className={selected === p.id ? 'is-selected' : ''}
                aria-pressed={selected === p.id}
                onClick={() => onSelect(p.id)}
              >
                <span className="bench-shirt">{p.shirt}</span>
                <span className="bench-name">{p.name}</span>
                <PlayerMarks p={p} />
                <RatingBadge rating={p.rating} role={null} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {unused.length > 0 && (
        <p className="match-unused">
          Non entrés : {unused.map((p) => lastName(p.name)).join(', ')}
        </p>
      )}
    </div>
  )
}

function PlayerPanel({
  p,
  team,
  onClose,
  onOpen,
}: {
  p: PlayerDetail
  team: TeamRef | null
  onClose: () => void
  onOpen: OpenPortrait
}) {
  return (
    <aside className="match-player" aria-label={`Match de ${p.name}`}>
      <div className="match-player-head">
        <Crest
          className="match-player-photo"
          imageUrl={p.image_url}
          fallback={initials(p.name)}
        />
        <div>
          <h3>{p.name}</h3>
          <p>
            {team?.name}
            {(p.match_position ?? p.position) &&
              ` · ${p.match_position ?? p.position}`} · {formatNumber(p.minutes, 0)}′
          </p>
        </div>
        <button
          type="button"
          className="match-player-close"
          onClick={onClose}
          aria-label="Fermer"
        >
          ×
        </button>
      </div>
      <div className="match-player-rating">
        {p.rating !== null ? (
          <>
            <RatingBadge rating={p.rating} role={p.rating_role} />
            <span>
              Note FootIQ du match
              {p.rating_role && <small>face aux {p.rating_role} du même niveau</small>}
            </span>
          </>
        ) : (
          <span>Pas de note FootIQ (moins de 30 minutes de jeu)</span>
        )}
      </div>
      {p.themes.map((theme) => (
        <div key={theme.label} className="match-player-theme">
          <h4>{theme.label}</h4>
          <dl>
            {theme.stats.map((s) => (
              <div key={s.key}>
                <dt>{s.label}</dt>
                <dd>{statValue(s)}</dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
      {p.in_app && (
        <button
          type="button"
          className="match-player-open"
          {...preload('player', p.id)}
          onClick={() => onOpen('player', p.id)}
        >
          Voir le portrait de {p.name} →
        </button>
      )}
    </aside>
  )
}

function TeamStats({ m }: { m: MatchDetail }) {
  return (
    <section className="match-block">
      <div className="match-block-head">
        <h2>Stats des équipes</h2>
      </div>
      <div className="match-stats-head">
        <span>{m.home.team?.name}</span>
        <span>{m.away.team?.name}</span>
      </div>
      <ul className="match-stats">
        {m.team_stats.map((s) => {
          const h = s.home ?? 0
          const a = s.away ?? 0
          const total = h + a || 1
          return (
            <li key={s.key}>
              <span className={`match-stat-value ${h > a ? 'is-lead' : ''}`}>
                {teamStatText(s, 'home')}
              </span>
              <span className="match-stat-label">{s.label}</span>
              <span className={`match-stat-value ${a > h ? 'is-lead' : ''}`}>
                {teamStatText(s, 'away')}
              </span>
              <span className="match-stat-bar" aria-hidden="true">
                <i className="is-home" style={{ width: `${(h / total) * 100}%` }} />
                <i className="is-away" style={{ width: `${(a / total) * 100}%` }} />
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
