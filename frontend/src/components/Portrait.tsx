import { useState, type CSSProperties, type ReactNode } from 'react'
import { TIERS, type Tier } from '../tiers'
import { urls, useApi } from '../api'
import { formatNumber, initials, percentileColor } from '../format'
import { countryName, formatDate, formatEuros } from '../profile'
import type { ClubPortrait, PlayerPortrait, PortraitStat, PortraitTheme } from '../types'
import { PlayerHeatmap } from './PlayerHeatmap'
import {
  FormChart,
  PassNetwork,
  ShotMap,
  type FormMatch,
  type PassNetworkData,
  type Shot,
} from './SeasonViz'
import { exportPlayerCard } from '../exportCard'
import { useWatchlist } from '../watchlist'
import type { DirectoryEntry } from '../directory'
import { EntityPicker, type ProfileEntity } from './ProfileExplorer'
import { PortraitSkeleton } from './Chrome'
import { Recents } from './Recents'
import { Crest, Icon, ResultsBar } from './ui'

export type PortraitKind = 'player' | 'club'
export type OpenPortrait = (kind: PortraitKind, id: string) => void

const FEET = { left: 'Gauche', right: 'Droit', both: 'Les deux' }

/** Un contrat dépassé signale une donnée ancienne : mieux vaut ne rien afficher. */
function contractText(iso: string | null) {
  return iso && new Date(iso) >= new Date() ? formatDate(iso) : null
}

function statValue(stat: PortraitStat, perLabel: string) {
  if (stat.value === null) return '—'
  if (stat.unit === 'percent') return `${formatNumber(stat.value, 1)} %`
  if (stat.unit === 'total') return formatNumber(stat.value)
  if (stat.unit === 'per_90') return `${formatNumber(stat.value, 2)} ${perLabel}`
  return formatNumber(stat.value, 2)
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

function PctBar({ value }: { value: number | null }) {
  return (
    <span className="portrait-bar" aria-hidden="true">
      <i className="portrait-bar-mid" />
      {value !== null && (
        <span style={{ width: `${value}%`, background: percentileColor(value) }} />
      )}
    </span>
  )
}

function Card({
  title,
  children,
  className = '',
}: {
  title: string
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`portrait-card ${className}`}>
      <h3>{title}</h3>
      {children}
    </section>
  )
}

/** Rang lisible : « 1er », « 2e »… */
function rank(n: number | null | undefined, feminine = false) {
  if (!n) return null
  return n === 1 ? (feminine ? '1re' : '1er') : `${n}e`
}

function FactCard({
  label,
  value,
  unit,
  notes,
  children,
}: {
  label: string
  value: ReactNode
  unit?: string
  notes?: (string | number | null | false | undefined)[]
  children?: ReactNode
}) {
  const shown = (notes ?? []).filter(
    (note): note is string => typeof note === 'string' && !!note,
  )
  return (
    <div className="fact-card">
      <span className="fact-label">{label}</span>
      <strong className="fact-value">
        {value}
        {unit && <small>{unit}</small>}
      </strong>
      {children}
      {shown.map((note) => (
        <span key={note} className="fact-note">
          {note}
        </span>
      ))}
    </div>
  )
}

function Bar({ value }: { value: number }) {
  return (
    <span className="fact-bar" aria-hidden="true">
      <span style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </span>
  )
}

function contractLeft(months: number | null | undefined) {
  if (months === null || months === undefined) return null
  const years = Math.floor(months / 12)
  const rest = months % 12
  const parts = [
    years > 0 && `${years} an${years > 1 ? 's' : ''}`,
    rest > 0 && `${rest} mois`,
  ]
  return `encore ${parts.filter(Boolean).join(' et ') || 'moins d\u2019un mois'}`
}

function PlayerFacts({ p }: { p: PlayerPortrait }) {
  const h = p.highlights
  const contract = contractText(p.contract_until)
  const perNinety = (v: number | null | undefined) =>
    v !== null && v !== undefined ? `${formatNumber(v, 2)} par 90 min` : null
  return (
    <div className="fact-grid">
      <FactCard
        label="Profil"
        value={p.age !== null ? p.age : '—'}
        unit={p.age !== null ? ' ans' : undefined}
        notes={[
          p.nationality && countryName(p.nationality),
          [
            p.height_cm && `${p.height_cm} cm`,
            p.foot && `pied ${FEET[p.foot].toLowerCase()}`,
          ]
            .filter(Boolean)
            .join(' · '),
        ]}
      />
      <FactCard
        label="Valeur marchande"
        value={p.market_value_eur ? formatEuros(p.market_value_eur) : '—'}
        notes={[
          // un rang lointain (« 1182e ») ne dit rien : on ne garde que les rangs parlants
          h.value?.top5_rank && h.value.top5_rank <= 100
            ? `${rank(h.value.top5_rank)} joueur le plus cher ${p.tier_of}`
            : h.value?.group_rank && h.value.group_rank <= 30
              ? `${rank(h.value.group_rank, true)} valeur des ${p.cohort_label} ${p.tier_of}`
              : null,
          contract && `Contrat jusqu\u2019au ${contract}`,
          contractLeft(h.contract_months),
        ]}
      />
      <FactCard
        label="Temps de jeu"
        value={formatNumber(p.minutes)}
        unit=" min"
        notes={[
          `${p.matches} matchs${p.starts !== null ? `, dont ${p.starts} titularisations` : ''}`,
        ]}
      >
        <Bar value={p.playing_time_pct} />
        <span className="fact-note strong">
          {formatNumber(p.playing_time_pct)} % des minutes de son club · {p.usage}
        </span>
      </FactCard>
      <FactCard
        label="Buts"
        value={p.goals ?? '—'}
        notes={[
          h.goals?.team_rank && `${rank(h.goals.team_rank)} buteur de son club`,
          h.goals?.top5_rank &&
            h.goals.top5_rank <= 50 &&
            `${rank(h.goals.top5_rank)} ${p.tier_of}`,
          h.goal_share !== undefined && `${h.goal_share} % des buts de son équipe`,
          perNinety(h.goals?.per_90),
        ]}
      />
      <FactCard
        label="Passes décisives"
        value={p.assists ?? '—'}
        notes={[
          h.assists?.team_rank && `${rank(h.assists.team_rank)} passeur de son club`,
          h.assists?.top5_rank &&
            h.assists.top5_rank <= 50 &&
            `${rank(h.assists.top5_rank)} ${p.tier_of}`,
          perNinety(h.assists?.per_90),
        ]}
      />
      <FactCard
        label="Note moyenne"
        value={p.average_rating !== null ? formatNumber(p.average_rating, 2) : '—'}
        unit={p.average_rating !== null ? ' / 10' : undefined}
        notes={[
          h.rating &&
            `${rank(h.rating.group_rank)} des ${h.rating.group_size} ${p.cohort_label} ${p.tier_of}`,
        ]}
      >
        {p.average_rating !== null && <Bar value={(p.average_rating - 5) * 25} />}
      </FactCard>
    </div>
  )
}

function ClubFacts({ c }: { c: ClubPortrait }) {
  const h = c.highlights
  return (
    <div className="fact-grid">
      <FactCard
        label="Classement"
        value={rank(c.rank)}
        unit={` / ${c.league_size}`}
        notes={[c.league, `${c.points} points en ${c.matches} matchs`]}
      />
      <FactCard
        label="Points par match"
        value={h.points_per_match !== null ? formatNumber(h.points_per_match, 2) : '—'}
        notes={[
          `${h.goal_difference > 0 ? '+' : ''}${h.goal_difference} de différence de buts`,
        ]}
      >
        <ResultsBar wins={c.wins} draws={c.draws} losses={c.losses} />
      </FactCard>
      <FactCard
        label="Attaque"
        value={c.goals_for}
        unit=" buts"
        notes={[
          h.goals_for_per_match !== null &&
            `${formatNumber(h.goals_for_per_match, 2)} par match`,
          `${rank(h.attack_league_rank, true)} attaque de ${c.league}`,
          `${rank(h.attack_top5_rank, true)} ${c.tier_of}`,
        ]}
      />
      <FactCard
        label="Défense"
        value={c.goals_against}
        unit=" encaissés"
        notes={[
          h.goals_against_per_match !== null &&
            `${formatNumber(h.goals_against_per_match, 2)} par match`,
          `${rank(h.defence_league_rank, true)} défense de ${c.league}`,
          `${rank(h.defence_top5_rank, true)} ${c.tier_of}`,
        ]}
      />
    </div>
  )
}

function Themes({ themes, perLabel }: { themes: PortraitTheme[]; perLabel: string }) {
  return (
    <Card title="Niveau par domaine">
      <p className="portrait-hint">
        Centile moyen du domaine. Clique pour voir le détail.
      </p>
      <div className="portrait-themes">
        {themes.map((theme) => (
          <details key={theme.key} className="portrait-theme">
            <summary>
              <span className="portrait-theme-name">{theme.label}</span>
              <PctBar value={theme.percentile} />
              <Pct value={theme.percentile} />
            </summary>
            <ul>
              {theme.stats.map((stat) => (
                <li key={stat.key}>
                  <span>
                    {stat.label}
                    {stat.lower_is_better && <small> (moins = mieux)</small>}
                  </span>
                  <span className="portrait-stat-value">{statValue(stat, perLabel)}</span>
                  <Pct value={stat.percentile} />
                </li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </Card>
  )
}

function StrengthList({
  title,
  items,
  empty,
  perLabel,
  tone,
}: {
  title: string
  items: PortraitStat[]
  empty: string
  perLabel: string
  tone: 'good' | 'bad'
}) {
  return (
    <div className={`portrait-traits ${tone}`}>
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="portrait-hint">{empty}</p>
      ) : (
        <ul>
          {items.map((stat) => (
            <li key={stat.key}>
              <Pct value={stat.percentile} />
              <span>
                <strong>{stat.label}</strong>
                <small>
                  {statValue(stat, perLabel)}
                  {stat.meaning && ` · ${stat.meaning}`}
                </small>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Traits({
  strengths,
  weaknesses,
  perLabel,
}: {
  strengths: PortraitStat[]
  weaknesses: PortraitStat[]
  perLabel: string
}) {
  return (
    <Card title="Forces et faiblesses">
      <div className="portrait-traits-grid">
        <StrengthList
          title="Points forts"
          items={strengths}
          empty="Aucune stat au-dessus du 75e centile."
          perLabel={perLabel}
          tone="good"
        />
        <StrengthList
          title="Points faibles"
          items={weaknesses}
          empty="Aucune stat sous le 30e centile."
          perLabel={perLabel}
          tone="bad"
        />
      </div>
    </Card>
  )
}

/** « Comment il joue » : rubriques courtes (résumé, avec / sans le ballon, terrain, à travailler). */
function PlaySections({ sections }: { sections: PlayerPortrait['play'] }) {
  return (
    <div className="play-sections">
      {sections.map((section) => (
        <section
          key={section.title}
          className={`play-section ${/^(À travailler|À surveiller)/.test(section.title) ? 'weak' : ''}`}
        >
          <h4>{section.title}</h4>
          {section.kind === 'list' ? (
            <ul>
              {section.lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : (
            section.lines.map((line) => <p key={line}>{line}</p>)
          )}
        </section>
      ))}
    </div>
  )
}

function Archetypes({
  items,
  title,
}: {
  items: { name: string; why: string; score?: number }[]
  title?: string
}) {
  if (items.length === 0) return null
  return (
    <>
      {title && <h4 className="portrait-subtitle">{title}</h4>}
      <ul className="portrait-archetypes">
        {items.map((item, index) => (
          <li
            key={item.name}
            className={index === 0 && item.score !== undefined ? 'main' : ''}
          >
            <span className="portrait-archetype-head">
              <strong>{item.name}</strong>
              {item.score !== undefined && (
                <span className="portrait-archetype-score">
                  <PctBar value={item.score} />
                  <b>{item.score}</b>
                </span>
              )}
            </span>
            <span>{item.why}</span>
          </li>
        ))}
      </ul>
    </>
  )
}

function PersonRow({
  imageUrl,
  name,
  detail,
  note,
  badge,
  onClick,
  round = true,
}: {
  imageUrl: string | null
  name: string
  detail: string
  note?: string
  badge: ReactNode
  onClick: () => void
  round?: boolean
}) {
  return (
    <li>
      <button type="button" className="portrait-person" onClick={onClick}>
        <Crest
          className={`ranking-entity-icon ${round ? 'ranking-player-icon' : ''}`}
          imageUrl={imageUrl}
          fallback={initials(name)}
        />
        <span>
          <strong>{name}</strong>
          <small>{detail}</small>
          {note && <small className="portrait-person-note">{note}</small>}
        </span>
        {badge}
      </button>
    </li>
  )
}

function Similarity({ score }: { score: number }) {
  return <span className="portrait-similarity">{score} %</span>
}

function PlayerView({
  p,
  onSelect,
  onOpen,
  onAsk,
}: {
  p: PlayerPortrait
  onSelect: (id: string) => void
  onOpen: OpenPortrait
  onAsk?: (question: string) => void
}) {
  const [similarTier, setSimilarTier] = useState<Tier | 'all'>('all')
  const similarTiers = TIERS.filter((item) => p.similar_by_tier?.[item.key])
  const season = useApi<{ form: FormMatch[]; shots: Shot[] }>(urls.playerSeason(p.id))
  const watch = useWatchlist()
  const similar =
    similarTier === 'all' ? p.similar : (p.similar_by_tier?.[similarTier] ?? [])
  return (
    <>
      <header className="portrait-hero">
        <Crest
          className="portrait-photo"
          imageUrl={p.image_url}
          fallback={initials(p.name)}
        />
        <div className="portrait-id">
          <p className="portrait-kicker">
            {p.position_detail ?? p.position ?? 'Poste non renseigné'}
            {p.secondary_detail && p.secondary_detail !== p.position_detail
              ? ` · aussi ${p.secondary_detail.toLowerCase()}`
              : ''}
          </p>
          <h2>{p.name}</h2>
          {p.team && (
            <button
              type="button"
              className="portrait-club-link"
              onClick={() => p.team_id && onOpen('club', p.team_id)}
              disabled={!p.team_id}
              title="Voir le portrait du club"
            >
              {p.team_image_url && <img src={p.team_image_url} alt="" />}
              {p.team}
              {p.league && <small> · {p.league}</small>}
            </button>
          )}
          <div className="portrait-tags">
            {p.role && (
              <span
                className="portrait-tag role"
                title="Groupe de joueurs au profil proche"
              >
                {p.role.name}
              </span>
            )}
            <span className="portrait-tag">{p.usage}</span>
            {!p.in_cohort && (
              <span className="portrait-tag warn">Peu de minutes : prudence</span>
            )}
          </div>
        </div>
        {p.index !== null && <IndexBadge p={p} />}
        <HeroActions
          onAsk={
            onAsk &&
            (() =>
              onAsk(
                `Fais-moi un rapport avec graphiques sur ${p.name}${p.team ? ` (${p.team})` : ''}`,
              ))
          }
          pinned={watch.has(p.id)}
          onPin={() => watch.toggle(p.id)}
          onExport={() => exportPlayerCard(p)}
        />
      </header>

      <PlayerFacts p={p} />

      <Card title="Forme de la saison" className="portrait-form">
        {season.data ? (
          season.data.form.length > 1 ? (
            <FormChart form={season.data.form} />
          ) : (
            <p className="portrait-hint">
              Pas encore assez de matchs pour tracer sa forme.
            </p>
          )
        ) : season.error ? (
          <p className="portrait-hint">Forme indisponible pour l’instant.</p>
        ) : (
          <div className="viz-loading" aria-busy="true" />
        )}
      </Card>

      <div className="portrait-grid">
        <div className="portrait-col">
          <Card title="Comment il joue">
            <PlaySections sections={p.play} />
            <Archetypes items={p.archetypes} title="Rôles qui lui correspondent" />
          </Card>
          {p.heatmap ? (
            <Card title="Zones occupées" className="portrait-heatmap">
              <PlayerHeatmap heatmap={p.heatmap} />
            </Card>
          ) : null}
        </div>
        <div className="portrait-col">
          <Themes themes={p.themes} perLabel="/ 90 min" />
          <Traits strengths={p.strengths} weaknesses={p.weaknesses} perLabel="/ 90 min" />
          {p.similar.length > 0 && (
            <Card title="Profils similaires">
              <p className="portrait-hint">
                Même façon de jouer, quel que soit le niveau : rôles et zones occupées.
              </p>
              {similarTiers.length > 1 && (
                <div
                  className="similar-tiers"
                  role="group"
                  aria-label="Niveau des profils"
                >
                  {[{ key: 'all' as const, short: 'Tous niveaux' }, ...similarTiers].map(
                    (item) => (
                      <button
                        key={item.key}
                        type="button"
                        aria-pressed={similarTier === item.key}
                        onClick={() => setSimilarTier(item.key)}
                      >
                        {item.short}
                      </button>
                    ),
                  )}
                </div>
              )}
              {similar.length === 0 && (
                <p className="portrait-hint">
                  Aucun profil proche à ce niveau pour l’instant.
                </p>
              )}
              <ul className="portrait-people">
                {similar.map((other) => (
                  <PersonRow
                    key={other.id}
                    imageUrl={other.image_url}
                    name={other.name}
                    detail={[
                      other.position_detail,
                      other.team,
                      other.tier !== p.tier && other.league,
                      other.age && `${other.age} ans`,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    note={[
                      other.role,
                      ...other.reasons.filter((r) => !r.startsWith('même rôle')),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    badge={<Similarity score={other.score} />}
                    onClick={() => onSelect(other.id)}
                  />
                ))}
              </ul>
            </Card>
          )}
          {p.position !== 'Gardien' && (
            <Card title="Carte des tirs">
              {season.data ? (
                <ShotMap shots={season.data.shots} />
              ) : (
                <div className="viz-loading" aria-busy="true" />
              )}
            </Card>
          )}
        </div>
      </div>
    </>
  )
}

const sinceDate = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {
    day: 'numeric',
    month: 'long',
  })

/** Indice de niveau du joueur et son évolution depuis la mise à jour précédente. */
function IndexBadge({ p }: { p: PlayerPortrait }) {
  const change = p.index_change
  return (
    <div
      className="portrait-index"
      title={`Indice FootIQ : moyenne pondérée de ses centiles sur les stats clés du poste, face aux ${p.cohort_label} ${p.tier_of}.`}
    >
      <span
        className="portrait-index-ring"
        style={
          {
            '--pct': `${p.index}%`,
            '--ring': percentileColor(p.index ?? 0),
          } as CSSProperties
        }
      >
        <strong>{p.index}</strong>
      </span>
      <span className="portrait-index-text">
        <small>Indice FootIQ</small>
        {change !== null && p.index_since ? (
          <span
            className={`portrait-index-change ${change > 0 ? 'up' : change < 0 ? 'down' : ''}`}
          >
            {change > 0 ? '▲' : change < 0 ? '▼' : '='}{' '}
            {formatNumber(Math.abs(change), 1)}{' '}
            <em>depuis le {sinceDate(p.index_since)}</em>
          </span>
        ) : (
          <span className="portrait-index-change">
            <em>sur 100, face à son poste</em>
          </span>
        )}
      </span>
    </div>
  )
}

/** Actions du portrait : rapport rédigé par l'assistant, lien à copier. */
function HeroActions({
  onAsk,
  pinned,
  onPin,
  onExport,
}: {
  onAsk?: () => void
  pinned?: boolean
  onPin?: () => void
  onExport?: () => Promise<void>
}) {
  const [copied, setCopied] = useState(false)
  const [exporting, setExporting] = useState(false)
  return (
    <div className="portrait-actions">
      {onAsk && (
        <button type="button" className="portrait-action primary" onClick={onAsk}>
          <Icon name="chat" />
          Rapport IA
        </button>
      )}
      {onPin && (
        <button
          type="button"
          className={`portrait-action pin ${pinned ? 'is-on' : ''}`}
          aria-pressed={pinned}
          onClick={onPin}
          title={pinned ? 'Retirer de ma liste' : 'Ajouter à ma liste de suivi'}
        >
          <StarIcon filled={!!pinned} />
          {pinned ? 'Suivi' : 'Suivre'}
        </button>
      )}
      {onExport && (
        <button
          type="button"
          className="portrait-action"
          disabled={exporting}
          title="Télécharger une carte de profil (PNG, format réseaux sociaux)"
          onClick={() => {
            setExporting(true)
            onExport().finally(() => setExporting(false))
          }}
        >
          {exporting ? 'Création…' : 'Image'}
        </button>
      )}
      <button
        type="button"
        className="portrait-action"
        onClick={() => {
          navigator.clipboard?.writeText(window.location.href).then(
            () => {
              setCopied(true)
              window.setTimeout(() => setCopied(false), 1800)
            },
            () => undefined,
          )
        }}
      >
        {copied ? 'Lien copié' : 'Copier le lien'}
      </button>
    </div>
  )
}

function StyleAxes({
  axes,
  of,
  size,
}: {
  axes: ClubPortrait['style']
  of: string
  size: number
}) {
  return (
    <Card title="Identité de jeu">
      <p className="portrait-hint">
        Position du club parmi les {size} clubs {of} sur chaque axe de style.
      </p>
      <div className="portrait-axes">
        {axes.map((axis) => (
          <div key={axis.key} className="portrait-axis">
            <div className="portrait-axis-head">
              <strong>{axis.label}</strong>
              <span>{axis.percentile}e centile</span>
            </div>
            <div className="portrait-axis-track" aria-hidden="true">
              <i style={{ left: `${axis.percentile}%` }} />
            </div>
            <div className="portrait-axis-ends">
              <span className={axis.percentile <= 35 ? 'on' : ''}>{axis.low}</span>
              <span className={axis.percentile >= 65 ? 'on' : ''}>{axis.high}</span>
            </div>
          </div>
        ))}
      </div>
    </Card>
  )
}

function ClubView({
  c,
  onSelect,
  onOpen,
  onAsk,
  imageOf,
}: {
  c: ClubPortrait
  onSelect: (id: string) => void
  onOpen: OpenPortrait
  onAsk?: (question: string) => void
  imageOf: (id: string, url: string | null) => string | null
}) {
  const network = useApi<PassNetworkData>(urls.teamNetwork(c.id))
  return (
    <>
      <header className="portrait-hero">
        <Crest
          className="portrait-photo club"
          imageUrl={imageOf(c.id, c.image_url)}
          fallback={initials(c.name)}
        />
        <div className="portrait-id">
          <p className="portrait-kicker">{c.league}</p>
          <h2>{c.name}</h2>
          <div className="portrait-tags">
            <span className="portrait-tag role">
              {c.rank === 1 ? '1er' : `${c.rank}e`} sur {c.league_size}
            </span>
            {c.archetypes.map((item) => (
              <span key={item.name} className="portrait-tag" title={item.why}>
                {item.name}
              </span>
            ))}
          </div>
        </div>
        <HeroActions
          onAsk={
            onAsk && (() => onAsk(`Fais-moi un rapport avec graphiques sur ${c.name}`))
          }
        />
      </header>

      <ClubFacts c={c} />

      <div className="portrait-grid">
        <div className="portrait-col">
          <StyleAxes axes={c.style} of={c.tier_of} size={c.cohort_size} />
          <Card title="Comment elle joue">
            <PlaySections sections={c.play} />
            <Archetypes items={c.archetypes} title="Profils reconnus" />
          </Card>
          <Card title="Réseau de passes" className="portrait-network">
            {network.data ? (
              <PassNetwork data={network.data} />
            ) : network.error ? (
              <p className="portrait-hint">Réseau de passes indisponible.</p>
            ) : (
              <div className="viz-loading" aria-busy="true" />
            )}
          </Card>
        </div>
        <div className="portrait-col">
          <Themes themes={c.themes} perLabel="/ match" />
          <Traits strengths={c.strengths} weaknesses={c.weaknesses} perLabel="/ match" />
          {c.key_players.length > 0 && (
            <Card title="Joueurs clés">
              <p className="portrait-hint">
                Les plus utilisés cette saison, avec leur rôle et leur part des minutes du
                club.
              </p>
              <ul className="portrait-people">
                {c.key_players.map((player) => (
                  <PersonRow
                    key={player.id}
                    imageUrl={player.image_url}
                    name={player.name}
                    detail={[player.position_detail ?? player.position, player.role]
                      .filter(Boolean)
                      .join(' · ')}
                    badge={
                      <span className="portrait-similarity">
                        {player.playing_time_pct} %
                      </span>
                    }
                    onClick={() => onOpen('player', player.id)}
                  />
                ))}
              </ul>
              {c.leaders.length > 0 && (
                <div className="portrait-leaders">
                  {c.leaders.map((leader) => (
                    <button
                      key={leader.label}
                      type="button"
                      onClick={() => onOpen('player', leader.id)}
                    >
                      <small>{leader.label}</small>
                      <strong>{leader.name}</strong>
                      <span>
                        {formatNumber(leader.value)}
                        {leader.unit ? ` ${leader.unit}` : ''}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </Card>
          )}
          {c.similar.length > 0 && (
            <Card title="Clubs au profil proche">
              <ul className="portrait-people">
                {c.similar.map((other) => (
                  <PersonRow
                    key={other.id}
                    imageUrl={imageOf(other.id, other.image_url)}
                    name={other.name}
                    detail={other.league ?? ''}
                    badge={<Similarity score={other.score} />}
                    onClick={() => onSelect(other.id)}
                    round={false}
                  />
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </>
  )
}

export function StarIcon({ filled }: { filled: boolean }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="star-icon">
      <path
        d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"
        fill={filled ? 'currentColor' : 'none'}
      />
    </svg>
  )
}

export function PortraitPanel({
  kind,
  entities,
  search,
  recents,
  initialId,
  focus,
  onOpen,
  onAsk,
}: {
  kind: PortraitKind
  /** Entités du niveau affiché (pour les écussons manquants). */
  entities: ProfileEntity[]
  /** Entités proposées à la recherche : tous niveaux. */
  search: ProfileEntity[]
  recents: DirectoryEntry[]
  initialId: string | undefined
  focus?: { id: string; nonce: number }
  onOpen: OpenPortrait
  onAsk?: (question: string) => void
}) {
  // La fiche affichée vient de l'application (adresse de la page), sinon un titulaire par défaut.
  const id = focus?.id ?? initialId
  // Le portrait n'a pas toujours l'écusson : celui de la liste de recherche prend le relais.
  const images = new Map(entities.map((entity) => [entity.id, entity.imageUrl]))
  const imageOf = (entityId: string, url: string | null) =>
    url ?? images.get(entityId) ?? null
  const url = id
    ? kind === 'player'
      ? urls.playerPortrait(id)
      : urls.clubPortrait(id)
    : null
  const { data, error, loading, reload } = useApi<PlayerPortrait | ClubPortrait>(url)

  const select = (next: string) => onOpen(kind, next)

  return (
    <section
      className="club-ranking-panel portrait-panel"
      aria-label={kind === 'player' ? 'Portrait du joueur' : 'Portrait du club'}
    >
      <div className="club-ranking-toolbar">
        <EntityPicker
          entities={search.length ? search : entities}
          label={
            kind === 'player'
              ? 'Rechercher un joueur, tous niveaux'
              : 'Rechercher un club, tous niveaux'
          }
          placeholder="Tape au moins 2 lettres"
          onPick={(entity) => select(entity.id)}
        />
        <Recents
          entries={recents.filter((entry) => entry.kind === kind && entry.id !== id)}
          onOpen={onOpen}
          className="is-inline"
        />
      </div>
      {loading ? (
        <PortraitSkeleton />
      ) : error ? (
        <div className="message-panel error-panel" role="alert">
          <div className="message-icon">!</div>
          <div>
            <h2>Portrait indisponible</h2>
            <p>{error}</p>
            <button className="retry-button" onClick={reload}>
              Réessayer
            </button>
          </div>
        </div>
      ) : data?.kind === 'player' ? (
        <PlayerView p={data} onSelect={select} onOpen={onOpen} onAsk={onAsk} />
      ) : data?.kind === 'club' ? (
        <ClubView
          c={data}
          onSelect={select}
          onOpen={onOpen}
          onAsk={onAsk}
          imageOf={imageOf}
        />
      ) : null}
    </section>
  )
}
