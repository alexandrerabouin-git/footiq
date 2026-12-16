import { useState } from 'react'
import { SEASON, urls, useApi } from '../api'
import type { AskAssistant } from '../App'
import type { OpenPortrait } from '../components/Portrait'
import { EntityPicker } from '../components/ProfileExplorer'
import { Recents } from '../components/Recents'
import { ScatterChart, type ScatterPoint } from '../components/ScatterChart'
import { Crest } from '../components/ui'
import { formatNumber, initials } from '../format'
import type { AppSection, SectionView } from '../sections'
import { tierOf, type Tier } from '../tiers'
import type { DirectoryEntry } from '../directory'
import type { PlayerCollection } from '../types'

type PlayerCard = {
  id: string
  name: string
  team: string | null
  team_id: string | null
  league: string | null
  image_url: string | null
  team_image_url: string | null
  position_detail: string | null
  age: number | null
}

type Risers = {
  since: string | null
  current: string | null
  players: (PlayerCard & { index: number; gain: number })[]
}

const longDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'long',
  })

type HomeData = {
  counts: { players: number; regulars: number; clubs: number; leagues: number }
  featured: (PlayerCard & {
    group: string
    role: string
    role_score: number
    radar: { label: string; value: number }[]
  })[]
  boards: {
    title: string
    subtitle: string
    reading: string
    key: string
    rows: (PlayerCard & { value: number; percentile: number | null })[]
  }[]
  styles: {
    axis: string
    title: string
    text: string
    clubs: {
      id: string
      name: string
      image_url: string | null
      league: string
      percentile: number
    }[]
  }[]
  scatter: (PlayerCard & { x: number; y: number })[]
}

/** Radar des rôles : à quel point le joueur correspond à chaque rôle de son poste. */
function RoleRadar({ axes }: { axes: { label: string; value: number }[] }) {
  const size = 220
  const c = size / 2
  const r = 62
  const point = (i: number, value: number) => {
    const angle = -Math.PI / 2 + (i / axes.length) * Math.PI * 2
    return [
      c + Math.cos(angle) * r * (value / 100),
      c + Math.sin(angle) * r * (value / 100),
    ]
  }
  const ring = (value: number) => axes.map((_, i) => point(i, value).join(',')).join(' ')
  return (
    <svg
      className="role-radar"
      viewBox={`-48 0 ${size + 96} ${size - 20}`}
      aria-hidden="true"
    >
      <g transform="translate(0 -10)">
        {[25, 50, 75, 100].map((v) => (
          <polygon key={v} points={ring(v)} className="role-radar-ring" />
        ))}
        {axes.map((_, i) => {
          const [x, y] = point(i, 100)
          return <line key={i} x1={c} y1={c} x2={x} y2={y} className="role-radar-ring" />
        })}
        <polygon
          points={axes.map((axis, i) => point(i, axis.value).join(',')).join(' ')}
          className="role-radar-shape"
        />
        {axes.map((axis, i) => {
          const [x, y] = point(i, 132)
          const words = axis.label.split(' ')
          const half = Math.ceil(words.length / 2)
          const lines =
            axis.label.length > 14
              ? [words.slice(0, half).join(' '), words.slice(half).join(' ')]
              : [axis.label]
          return (
            <text
              key={axis.label}
              x={x}
              y={y - (lines.length - 1) * 5}
              textAnchor={Math.abs(x - c) < 8 ? 'middle' : x > c ? 'start' : 'end'}
              className="role-radar-label"
            >
              {lines.map((line, j) => (
                <tspan key={j} x={x} dy={j === 0 ? 0 : 10}>
                  {line}
                </tspan>
              ))}
            </text>
          )
        })}
      </g>
    </svg>
  )
}

function SectionTitle({
  kicker,
  title,
  copy,
  action,
}: {
  kicker: string
  title: string
  copy: string
  action?: { label: string; onClick: () => void }
}) {
  return (
    <div className="home-section-title">
      <div>
        <p className="section-kicker">{kicker}</p>
        <h2>{title}</h2>
        <p>{copy}</p>
      </div>
      {action && (
        <button type="button" className="home-link" onClick={action.onClick}>
          {action.label} →
        </button>
      )}
    </div>
  )
}

/** Comment lire les chiffres : les trois idées qui structurent le site. */
const GUIDE = [
  {
    figure: '90′',
    title: 'Tout est ramené à 90 minutes',
    text: 'Un remplaçant et un titulaire se comparent à temps de jeu égal, pas au total de la saison.',
  },
  {
    figure: '85',
    title: 'Des centiles, pas des notes',
    text: '85 veut dire : mieux que 85 % des joueurs du même poste et du même niveau.',
  },
  {
    figure: '◎',
    title: 'Des rôles, pas seulement des postes',
    text: 'Les centiles et les zones occupées disent comment il joue : pivot, ailier dribbleur, relanceur…',
  },
]

const ASSISTANT_SUGGESTIONS = [
  'Un ailier dribbleur de moins de 21 ans en D2, à moins de 2 M€',
  'Rapport avec graphiques sur Lens comparé à Lille',
  'Qui joue comme Vitinha dans les ligues tremplins ?',
]

/** Invitation à poser une question à l'assistant, directement depuis l'accueil. */
function AssistantInvite({ onAsk }: { onAsk: AskAssistant }) {
  const [draft, setDraft] = useState('')
  return (
    <section className="home-assistant" aria-label="Assistant de scouting">
      <div className="home-assistant-text">
        <p className="section-kicker">Assistant IA</p>
        <h2>Pose ta question de scouting</h2>
        <p>
          Il cherche dans les données FootIQ, cite ses chiffres et peut rédiger un rapport
          avec graphiques.
        </p>
      </div>
      <form
        className="home-assistant-form"
        onSubmit={(event) => {
          event.preventDefault()
          if (draft.trim()) onAsk(draft.trim())
        }}
      >
        <input
          type="text"
          value={draft}
          maxLength={1500}
          placeholder="Ex. : un milieu relanceur de moins de 23 ans en Eredivisie"
          aria-label="Question pour l'assistant"
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" disabled={!draft.trim()}>
          Demander
        </button>
      </form>
      <div className="home-assistant-suggestions">
        {ASSISTANT_SUGGESTIONS.map((text) => (
          <button key={text} type="button" onClick={() => onAsk(text)}>
            {text}
          </button>
        ))}
      </div>
    </section>
  )
}

export function HomePage({
  tier,
  search,
  recents,
  onOpen,
  onView,
  onAsk,
}: {
  collection: PlayerCollection
  tier: Tier
  /** Recherche : joueurs et clubs de tous les niveaux. */
  search: DirectoryEntry[]
  recents: DirectoryEntry[]
  onOpen: OpenPortrait
  onView: (section: AppSection, view: SectionView) => void
  onAsk: AskAssistant
}) {
  const { data } = useApi<HomeData>(urls.home(tier))
  const { data: rising } = useApi<Risers>(urls.risers(tier))

  const scatterPoints: ScatterPoint[] = (data?.scatter ?? []).map((p) => ({
    id: p.id,
    name: p.name,
    detail: p.team ?? '',
    imageUrl: p.image_url,
    fallback: initials(p.name),
    club: p.team ? { name: p.team, imageUrl: p.team_image_url } : undefined,
    x: p.x,
    y: p.y,
  }))

  return (
    <div className="home">
      <section className="home-hero">
        <div className="home-hero-text">
          <p className="section-kicker">Analyse de données · {tierOf(tier).label}</p>
          <h1>
            Le football,
            <br />
            <span>décrypté par les données.</span>
          </h1>
          <p className="home-lead">
            Les stats avancées traduites en mots : rôle de chaque joueur, identité de jeu
            de chaque club, forces, faiblesses et profils similaires.{' '}
            {data ? formatNumber(data.counts.players) : '…'} joueurs et{' '}
            {data?.counts.clubs ?? '…'} clubs {tierOf(tier).of}, saison {SEASON}.
          </p>
          <div className="home-search">
            <EntityPicker
              entities={search}
              label="Rechercher un joueur ou un club, tous niveaux"
              placeholder="Mbappé, Arsenal, Lamine Yamal…"
              onPick={(entity) => {
                const found = search.find((item) => item.id === entity.id)
                if (found) onOpen(found.kind, found.id)
              }}
            />
          </div>
          <Recents entries={recents} onOpen={onOpen} />
          <div className="home-shortcuts">
            <button type="button" onClick={() => onView('player-stats', 'portrait')}>
              Portraits joueurs
            </button>
            <button type="button" onClick={() => onView('club-stats', 'portrait')}>
              Portraits clubs
            </button>
            <button type="button" onClick={() => onView('player-stats', 'profile')}>
              Comparer
            </button>
            <button type="button" onClick={() => onView('player-stats', 'ranking')}>
              Classements
            </button>
            <button type="button" onClick={() => onView('player-stats', 'chart')}>
              Graphiques
            </button>
          </div>
          {data && (
            <dl className="home-counts">
              <div>
                <dt>Joueurs analysés</dt>
                <dd>{formatNumber(data.counts.players)}</dd>
              </div>
              <div>
                <dt>Clubs</dt>
                <dd>{data.counts.clubs}</dd>
              </div>
              <div>
                <dt>Championnats</dt>
                <dd>{data.counts.leagues}</dd>
              </div>
            </dl>
          )}
          <ul className="home-trust" aria-label="Ce qu'il faut savoir">
            <li>Mise à jour chaque semaine</li>
            <li>Centiles par poste et par niveau</li>
            <li>Top 5, ligues tremplins et D2</li>
          </ul>
        </div>

        <div className="home-hero-chart">
          <div className="home-chart-head">
            <p className="section-kicker">Graphique du moment</p>
            <h2>Avant-centres : occasions et buts</h2>
            <p>
              xG hors penalty et buts par 90 min. Au-dessus de la diagonale, le joueur
              marque plus que ses occasions ne le laissent prévoir.
            </p>
          </div>
          {scatterPoints.length > 0 && (
            <div className="home-chart-frame">
              <ScatterChart
                points={scatterPoints}
                x={{ label: 'xG hors penalty / 90', format: (v) => formatNumber(v, 2) }}
                y={{ label: 'Buts / 90', format: (v) => formatNumber(v, 2) }}
                people
                searchLabel="Chercher un avant-centre"
                onPick={(id) => onOpen('player', id)}
              />
            </div>
          )}
          <button
            type="button"
            className="home-cta"
            onClick={() => onView('player-stats', 'chart')}
          >
            Créer mon graphique →
          </button>
        </div>
      </section>

      <section className="home-guide" aria-label="Lire les données">
        {GUIDE.map((item) => (
          <article key={item.title}>
            <span className="home-guide-figure" aria-hidden="true">
              {item.figure}
            </span>
            <div>
              <h3>{item.title}</h3>
              <p>{item.text}</p>
            </div>
          </article>
        ))}
      </section>

      <AssistantInvite onAsk={onAsk} />

      {data && data.featured.length > 0 && (
        <section className="home-block home-featured">
          <SectionTitle
            kicker="Rôles de jeu"
            title="Joueurs à la une"
            copy="Pour chaque poste, le titulaire qui incarne le mieux un rôle. Le chiffre est sa correspondance au rôle, sur 100 : la moyenne de ses centiles sur les stats qui définissent ce rôle. Le radar la montre pour chaque rôle du poste."
            action={{
              label: 'Tous les portraits',
              onClick: () => onView('player-stats', 'portrait'),
            }}
          />
          <div className="featured-row">
            {data.featured.map((player) => (
              <button
                key={player.id}
                type="button"
                className="featured-card"
                onClick={() => onOpen('player', player.id)}
              >
                <span className="featured-group">{player.group}</span>
                <RoleRadar axes={player.radar} />
                <span className="featured-id">
                  <Crest
                    className="ranking-entity-icon ranking-player-icon featured-photo"
                    imageUrl={player.image_url}
                    fallback={initials(player.name)}
                  />
                  <span>
                    <strong>{player.name}</strong>
                    <small>
                      {player.team} · {player.league}
                    </small>
                  </span>
                </span>
                <span className="featured-role">
                  <span>{player.role}</span>
                  <b title="Correspondance au rôle, sur 100">{player.role_score}</b>
                </span>
              </button>
            ))}
          </div>
        </section>
      )}

      {data && (
        <section className="home-block">
          <SectionTitle
            kicker="Par 90 minutes"
            title="Qui sort du lot"
            copy="Toutes les valeurs sont ramenées à 90 minutes, pour comparer à temps de jeu égal. Seuls les joueurs ayant disputé au moins 40 % des minutes de leur club sont classés."
            action={{
              label: 'Tous les classements',
              onClick: () => onView('player-stats', 'ranking'),
            }}
          />
          <div className="boards">
            {data.boards.map((board) => {
              const top = board.rows[0]?.value || 1
              return (
                <article key={board.key} className="board">
                  <header>
                    <h3>{board.title}</h3>
                    <p className="board-unit">{board.subtitle}</p>
                    <p className="board-reading">{board.reading}</p>
                  </header>
                  <ol>
                    {board.rows.map((row, index) => (
                      <li key={row.id}>
                        <button type="button" onClick={() => onOpen('player', row.id)}>
                          <span className="board-rank">{index + 1}</span>
                          <Crest
                            className="ranking-entity-icon ranking-player-icon board-photo"
                            imageUrl={row.image_url}
                            fallback={initials(row.name)}
                          />
                          <span className="board-name">
                            <strong>{row.name}</strong>
                            <small>
                              {row.team_image_url && (
                                <img src={row.team_image_url} alt="" loading="lazy" />
                              )}
                              {[row.team, row.position_detail]
                                .filter(Boolean)
                                .join(' · ')}
                            </small>
                          </span>
                          <span className="board-figure">
                            <span className="board-value">
                              {board.key === 'goals-xg' ? '+' : ''}
                              {formatNumber(row.value, 2)}
                            </span>
                            <span className="board-meter" aria-hidden="true">
                              <span style={{ width: `${(row.value / top) * 100}%` }} />
                            </span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </article>
              )
            })}
          </div>
        </section>
      )}

      {rising && rising.since && rising.players.length > 0 && (
        <section className="home-block">
          <SectionTitle
            kicker="Depuis la dernière mise à jour"
            title="Qui monte"
            copy={`Les joueurs dont l’indice de niveau a le plus progressé depuis les données du ${longDate(rising.since)}. L’indice est la moyenne de leurs centiles sur les stats clés de leur poste, sur 100.`}
          />
          <ol className="risers">
            {rising.players.map((player, index) => (
              <li key={player.id}>
                <button type="button" onClick={() => onOpen('player', player.id)}>
                  <span className="board-rank">{index + 1}</span>
                  <Crest
                    className="ranking-entity-icon ranking-player-icon board-photo"
                    imageUrl={player.image_url}
                    fallback={initials(player.name)}
                  />
                  <span className="board-name">
                    <strong>{player.name}</strong>
                    <small>
                      {player.team_image_url && (
                        <img src={player.team_image_url} alt="" loading="lazy" />
                      )}
                      <span>{player.team}</span>
                    </small>
                    <small className="riser-position">{player.position_detail}</small>
                  </span>
                  <span className="riser-figure">
                    <span className="riser-gain" title="Points d’indice gagnés">
                      ▲ {formatNumber(player.gain, 1)}
                    </span>
                    <small>indice {player.index}</small>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}

      {data && data.styles.length > 0 && (
        <section className="home-block">
          <SectionTitle
            kicker="Identités de jeu"
            title="Comment jouent les clubs"
            copy="Chaque club est situé sur six axes de style, en centiles face aux clubs du même niveau. Voici ceux qui incarnent le plus chaque façon de jouer."
            action={{
              label: 'Portraits de clubs',
              onClick: () => onView('club-stats', 'portrait'),
            }}
          />
          <div className="styles-grid">
            {data.styles.map((style) => (
              <article key={style.axis} className="style-card">
                <header>
                  <span className="style-axis">{style.axis}</span>
                  <h3>{style.title}</h3>
                  <p>{style.text}.</p>
                </header>
                <ol>
                  {style.clubs.map((club) => (
                    <li key={club.id}>
                      <button type="button" onClick={() => onOpen('club', club.id)}>
                        <Crest
                          className="ranking-entity-icon standing-crest"
                          imageUrl={club.image_url}
                          fallback={initials(club.name)}
                        />
                        <span className="style-club">
                          <strong>{club.name}</strong>
                          <small>{club.league}</small>
                        </span>
                        <span
                          className="style-pct"
                          title={`${club.percentile}e centile sur cet axe`}
                        >
                          {club.percentile}
                        </span>
                      </button>
                    </li>
                  ))}
                </ol>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
