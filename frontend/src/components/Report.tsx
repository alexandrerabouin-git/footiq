import { useRef, type ReactNode } from 'react'
import { preload, urls, useApi } from '../api'
import { formatNumber, initials, percentileColor } from '../format'
import { TEAM_PIZZA } from '../stats'
import type { ClubPortrait, PlayerPortrait, PortraitStat, PortraitTheme } from '../types'
import { Skeleton } from './Chrome'
import { PizzaChart, type PizzaSeries } from './PizzaChart'
import { PlayerHeatmap } from './PlayerHeatmap'
import type { OpenPortrait } from './Portrait'
import { Crest } from './ui'

/** Couleurs des entités comparées : les mêmes que la vue Profil. */
const SERIES_COLORS = ['#5b8cff', '#2fd07a']

const FOOT = { left: 'gauche', right: 'droit', both: 'les deux' } as const

type Entity = {
  id: string
  name: string
  themes: PortraitTheme[]
  key_stats?: PortraitStat[]
}

function money(value: number | null) {
  if (value === null) return '—'
  return value >= 1_000_000
    ? `${formatNumber(value / 1_000_000, 1)} M€`
    : `${formatNumber(value / 1000)} k€`
}

function statValue(stat: PortraitStat, per: string) {
  const value = stat.adjusted ?? stat.value
  if (value === null || value === undefined) return '—'
  if (stat.unit === 'percent') return `${formatNumber(value, 1)} %`
  if (stat.unit === 'per_90') return `${formatNumber(value, 2)} ${per}`
  if (stat.unit === 'total') return formatNumber(value)
  return formatNumber(value, 2)
}

/** Stat d'une entité, cherchée dans tous ses domaines. */
function findStat(entity: Entity, key: string) {
  const direct = entity.key_stats?.find((s) => s.key === key)
  if (direct) return direct
  for (const theme of entity.themes) {
    const stat = theme.stats.find((s) => s.key === key)
    if (stat) return stat
  }
  return undefined
}

function Pct({ value }: { value: number | null }) {
  if (value === null) return <b className="portrait-pct empty">—</b>
  return (
    <b
      className="portrait-pct"
      style={{ background: percentileColor(value) }}
      title={`${value}e centile`}
    >
      {value}
    </b>
  )
}

function Legend({ entities }: { entities: Entity[] }) {
  if (entities.length < 2) return null
  return (
    <p className="report-legend">
      {entities.map((entity, index) => (
        <span key={entity.id}>
          <i style={{ background: SERIES_COLORS[index] }} />
          {entity.name}
        </span>
      ))}
    </p>
  )
}

function Figure({
  title,
  hint,
  className,
  children,
}: {
  title: string
  hint: string
  className: string
  children: ReactNode
}) {
  return (
    <figure className={`report-figure ${className}`}>
      <figcaption>
        <strong>{title}</strong>
        <small>{hint}</small>
      </figcaption>
      {children}
    </figure>
  )
}

/** Barres horizontales : centile moyen par domaine (0 à 100, repère au 50e). */
function DomainBars({ entities }: { entities: Entity[] }) {
  const [main] = entities
  const comparing = entities.length > 1
  const percentileOf = (entity: Entity, key: string) =>
    entity.themes.find((theme) => theme.key === key)?.percentile ?? null
  return (
    <ul className="report-domains">
      {main.themes.map((theme) => (
        <li key={theme.key}>
          <span className="report-domain-name">{theme.label}</span>
          <span className="report-domain-bars">
            {entities.map((entity, index) => {
              const value = percentileOf(entity, theme.key)
              return (
                <span
                  key={entity.id}
                  className="report-domain-track"
                  title={`${entity.name}, ${theme.label} : ${value === null ? 'non mesuré' : `${value}e centile`}`}
                >
                  <i className="report-domain-mid" />
                  {value !== null && (
                    <span
                      style={{
                        width: `${Math.max(value, 2)}%`,
                        background: comparing
                          ? SERIES_COLORS[index]
                          : percentileColor(value),
                      }}
                    />
                  )}
                </span>
              )
            })}
          </span>
          <span className="report-domain-values">
            {entities.map((entity) => (
              <Pct key={entity.id} value={percentileOf(entity, theme.key)} />
            ))}
          </span>
        </li>
      ))}
    </ul>
  )
}

function Traits({
  strengths,
  weaknesses,
  per,
}: {
  strengths: PortraitStat[]
  weaknesses: PortraitStat[]
  per: string
}) {
  return (
    <Figure
      title="Forces et faiblesses"
      hint="Au-dessus du 75e et sous le 30e centile"
      className="report-traits"
    >
      {[
        { title: 'Forces', items: strengths, tone: 'good' },
        { title: 'Faiblesses', items: weaknesses, tone: 'bad' },
      ].map((block) => (
        <div key={block.title} className={`report-trait-list ${block.tone}`}>
          <h4>{block.title}</h4>
          {block.items.length === 0 ? (
            <p className="portrait-hint">Rien de marquant.</p>
          ) : (
            <ul>
              {block.items.map((stat) => (
                <li key={stat.key}>
                  <Pct value={stat.percentile} />
                  <span>
                    {stat.label} <small>{statValue(stat, per)}</small>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </Figure>
  )
}

/** Vue tableau des chiffres : la même information que les graphiques, lisible sans couleur. */
function StatsTable({
  rows,
  entities,
  per,
}: {
  rows: { key: string; label: string }[]
  entities: Entity[]
  per: string
}) {
  return (
    <details className="report-table">
      <summary>Voir les chiffres</summary>
      <table>
        <thead>
          <tr>
            <th scope="col">Stat</th>
            {entities.map((entity) => (
              <th key={entity.id} scope="col" colSpan={2}>
                {entity.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row">{row.label}</th>
              {entities.map((entity) => {
                const own = findStat(entity, row.key)
                return [
                  <td key={`${entity.id}-v`}>{own ? statValue(own, per) : '—'}</td>,
                  <td key={`${entity.id}-p`}>
                    <Pct value={own?.percentile ?? null} />
                  </td>,
                ]
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

function Facts({ facts }: { facts: [string, string][] }) {
  return (
    <dl className="report-facts">
      {facts.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Cadre commun : en-tête, contenu, boutons (portrait complet, impression du seul rapport). */
function ReportShell({
  label,
  kicker,
  name,
  imageUrl,
  round,
  sub,
  tags,
  onPortrait,
  children,
}: {
  label: string
  kicker: string
  name: string
  imageUrl: string | null
  round: boolean
  sub: string
  tags: string[]
  onPortrait: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLElement>(null)

  function print() {
    const node = ref.current
    if (!node) return
    node.classList.add('is-printing')
    document.body.classList.add('print-report')
    const done = () => {
      node.classList.remove('is-printing')
      document.body.classList.remove('print-report')
      window.removeEventListener('afterprint', done)
    }
    window.addEventListener('afterprint', done)
    window.print()
  }

  return (
    <section className="report" ref={ref} aria-label={label}>
      <header className="report-head">
        <Crest
          className={`portrait-photo ${round ? '' : 'club'}`}
          imageUrl={imageUrl}
          fallback={initials(name)}
        />
        <div>
          <p className="report-kicker">{kicker}</p>
          <h3>{name}</h3>
          <p className="report-sub">{sub}</p>
          {tags.length > 0 && (
            <span className="report-tags">
              {tags.map((tag, index) => (
                <span key={tag} className={`portrait-tag ${index === 0 ? 'role' : ''}`}>
                  {tag}
                </span>
              ))}
            </span>
          )}
        </div>
      </header>
      {children}
      <footer className="report-actions">
        <button type="button" onClick={onPortrait}>
          Portrait complet
        </button>
        <button type="button" onClick={print}>
          Imprimer ou PDF
        </button>
      </footer>
    </section>
  )
}

function Loading() {
  return (
    <section className="report is-loading" aria-busy="true" aria-live="polite">
      <span className="sr-only">Préparation du rapport…</span>
      <div className="report-skeleton-head">
        <Skeleton width={72} height={72} radius={36} />
        <div>
          <Skeleton width={160} height={12} />
          <Skeleton width={220} height={26} />
        </div>
      </div>
      <div className="report-skeleton-grid">
        <Skeleton height={260} radius={18} />
        <Skeleton height={260} radius={18} />
      </div>
    </section>
  )
}

type ReportProps = { id: string; compareId?: string | null; onOpen: OpenPortrait }

export function PlayerReport({ id, compareId, onOpen }: ReportProps) {
  const main = useApi<PlayerPortrait>(urls.playerPortrait(id))
  const other = useApi<PlayerPortrait>(compareId ? urls.playerPortrait(compareId) : null)

  if (main.error)
    return <p className="assistant-error">Rapport indisponible : {main.error}</p>
  if (!main.data || (compareId && !other.data && !other.error)) return <Loading />

  const p = main.data
  const players = other.data ? [p, other.data] : [p]
  const series: PizzaSeries[] = players.map((player, index) => ({
    id: player.id,
    name: player.name,
    color: SERIES_COLORS[index],
    values: p.key_stats.map(
      (stat) => player.key_stats.find((s) => s.key === stat.key)?.percentile ?? null,
    ),
  }))
  const per = '/ 90'

  return (
    <ShellFor
      kind="player"
      onOpen={onOpen}
      id={p.id}
      label={`Rapport sur ${p.name}`}
      kicker={`Rapport de scouting · ${p.position_detail ?? p.position ?? 'Poste inconnu'}`}
      name={p.name}
      imageUrl={p.image_url}
      sub={[
        p.team,
        p.league,
        p.nationality,
        p.foot && `pied ${FOOT[p.foot]}`,
        p.height_cm && `${p.height_cm} cm`,
      ]
        .filter(Boolean)
        .join(' · ')}
      tags={p.role ? [p.role.name] : []}
    >
      <Facts
        facts={[
          ['Âge', p.age ? `${p.age} ans` : '—'],
          ['Valeur', money(p.market_value_eur)],
          ['Contrat', p.contract_until ? p.contract_until.slice(0, 4) : '—'],
          [
            'Temps de jeu',
            `${formatNumber(p.minutes)} min · ${formatNumber(p.playing_time_pct)} %`,
          ],
          ['Buts · passes', `${p.goals ?? 0} · ${p.assists ?? 0}`],
        ]}
      />
      {other.data && (
        <p className="report-note">
          Comparé à <strong>{other.data.name}</strong> ({other.data.team},{' '}
          {other.data.league}). Chaque joueur est situé face à son propre niveau.
        </p>
      )}
      <div className="report-grid">
        <Figure
          title="Stats clés du poste"
          hint={`Centiles face aux ${p.cohort_size} ${p.cohort_label} ${p.tier_of}`}
          className="report-pizza"
        >
          <Legend entities={players} />
          <PizzaChart axes={p.key_stats.map((stat) => stat.label)} series={series} />
        </Figure>
        <Figure
          title="Niveau par domaine"
          hint="Centile moyen du domaine · repère au 50e"
          className="report-domains-fig"
        >
          <Legend entities={players} />
          <DomainBars entities={players} />
        </Figure>
        {p.heatmap && (
          <Figure
            title="Zones occupées"
            hint="Où il touche le ballon"
            className="report-heat"
          >
            <PlayerHeatmap heatmap={p.heatmap} />
          </Figure>
        )}
        <Traits strengths={p.strengths} weaknesses={p.weaknesses} per={per} />
      </div>
      <StatsTable rows={p.key_stats} entities={players} per={per} />
    </ShellFor>
  )
}

/** Axes de style à deux pôles : un repère par club, sans jugement « bon / mauvais ». */
function StyleAxes({ clubs }: { clubs: ClubPortrait[] }) {
  const [main] = clubs
  const comparing = clubs.length > 1
  return (
    <ul className="report-styles">
      {main.style.map((axis) => (
        <li key={axis.key}>
          <div className="report-style-head">
            <strong>{axis.label}</strong>
            <span>
              {clubs
                .map((club) => club.style.find((s) => s.key === axis.key)?.percentile)
                .map((value) => (value === undefined ? '—' : `${value}e`))
                .join(' · ')}{' '}
              centile
            </span>
          </div>
          <div className="report-style-track" aria-hidden="true">
            {clubs.map((club, index) => {
              const value = club.style.find((s) => s.key === axis.key)?.percentile
              return value === undefined ? null : (
                <i
                  key={club.id}
                  title={`${club.name} : ${value}e centile`}
                  style={{
                    left: `${value}%`,
                    background: comparing ? SERIES_COLORS[index] : 'var(--accent)',
                  }}
                />
              )
            })}
          </div>
          <div className="report-style-ends">
            <span>{axis.low}</span>
            <span>{axis.high}</span>
          </div>
        </li>
      ))}
    </ul>
  )
}

export function ClubReport({ id, compareId, onOpen }: ReportProps) {
  const main = useApi<ClubPortrait>(urls.clubPortrait(id))
  const other = useApi<ClubPortrait>(compareId ? urls.clubPortrait(compareId) : null)

  if (main.error)
    return <p className="assistant-error">Rapport indisponible : {main.error}</p>
  if (!main.data || (compareId && !other.data && !other.error)) return <Loading />

  const c = main.data
  const clubs = other.data ? [c, other.data] : [c]
  const axes = TEAM_PIZZA.map((item) => ({ ...item, key: item.key.split(':').at(-1)! }))
  const series: PizzaSeries[] = clubs.map((club, index) => ({
    id: club.id,
    name: club.name,
    color: SERIES_COLORS[index],
    values: axes.map((axis) => findStat(club, axis.key)?.percentile ?? null),
  }))
  const per = '/ match'
  const rank = c.rank === 1 ? '1er' : `${c.rank}e`
  const h = c.highlights

  return (
    <ShellFor
      kind="club"
      onOpen={onOpen}
      id={c.id}
      label={`Rapport sur ${c.name}`}
      kicker={`Rapport club · ${c.tier_label}`}
      name={c.name}
      imageUrl={c.image_url}
      sub={`${c.league} · ${rank} sur ${c.league_size} · ${c.matches} matchs`}
      tags={c.archetypes.map((item) => item.name)}
    >
      <Facts
        facts={[
          ['Classement', `${rank} / ${c.league_size}`],
          [
            'Points',
            `${c.points}${h.points_per_match !== null ? ` · ${formatNumber(h.points_per_match, 2)} / m` : ''}`,
          ],
          ['Bilan', `${c.wins} V · ${c.draws} N · ${c.losses} D`],
          ['Buts pour', `${c.goals_for}`],
          ['Buts contre', `${c.goals_against}`],
          [
            'Différence',
            `${h.goal_difference > 0 ? '+' : ''}${formatNumber(h.goal_difference)}`,
          ],
        ]}
      />
      {other.data && (
        <p className="report-note">
          Comparé à <strong>{other.data.name}</strong> ({other.data.league}). Chaque club
          est situé face aux clubs de son propre niveau.
        </p>
      )}
      <div className="report-grid is-club">
        <Figure
          title="Profil statistique"
          hint={`Centiles face aux ${c.cohort_size} clubs ${c.tier_of}`}
          className="report-pizza"
        >
          <Legend entities={clubs} />
          <PizzaChart axes={axes.map((axis) => axis.label)} series={series} />
        </Figure>
        <Figure
          title="Identité de jeu"
          hint="Où se situe le club entre deux façons de jouer"
          className="report-style-fig"
        >
          <Legend entities={clubs} />
          <StyleAxes clubs={clubs} />
        </Figure>
        <Figure
          title="Niveau par domaine"
          hint="Centile moyen du domaine · repère au 50e"
          className="report-domains-fig"
        >
          <Legend entities={clubs} />
          <DomainBars entities={clubs} />
        </Figure>
        <Traits strengths={c.strengths} weaknesses={c.weaknesses} per={per} />
        {c.key_players.length > 0 && (
          <Figure
            title="Joueurs clés"
            hint="Les plus utilisés, avec leur rôle et leur part des minutes"
            className="report-squad"
          >
            <ul className="report-people">
              {c.key_players.map((player) => (
                <li key={player.id}>
                  <button
                    type="button"
                    {...preload('player', player.id)}
                    onClick={() => onOpen('player', player.id)}
                  >
                    <Crest
                      className="assistant-crest player"
                      imageUrl={player.image_url}
                      fallback={initials(player.name)}
                    />
                    <span className="report-person">
                      <strong>{player.name}</strong>
                      <small>
                        {[player.position_detail ?? player.position, player.role]
                          .filter(Boolean)
                          .join(' · ')}
                      </small>
                    </span>
                    <b>{player.playing_time_pct} %</b>
                  </button>
                </li>
              ))}
            </ul>
            {c.leaders.length > 0 && (
              <p className="report-leaders">
                {c.leaders.map((leader) => (
                  <span key={leader.label}>
                    {leader.label} : <strong>{leader.name}</strong> (
                    {formatNumber(leader.value)}
                    {leader.unit ? ` ${leader.unit}` : ''})
                  </span>
                ))}
              </p>
            )}
          </Figure>
        )}
      </div>
      <StatsTable rows={axes} entities={clubs} per={per} />
    </ShellFor>
  )
}

function ShellFor({
  kind,
  id,
  onOpen,
  ...props
}: Omit<Parameters<typeof ReportShell>[0], 'onPortrait' | 'round'> & {
  kind: 'player' | 'club'
  id: string
  onOpen: OpenPortrait
}) {
  return (
    <ReportShell
      {...props}
      round={kind === 'player'}
      onPortrait={() => onOpen(kind, id)}
    />
  )
}
