import { Activity, useCallback, useMemo, useState } from 'react'
import { formatEuros } from '../profile'
import { preload, urls, useApi } from '../api'
import { FeatureSelect } from '../components/FeatureSelect'
import { ScatterChart } from '../components/ScatterChart'
import { ModeSwitch } from '../components/stat'
import type { AskAssistant } from '../App'
import { PortraitPanel, type OpenPortrait } from '../components/Portrait'
import type { DirectoryEntry } from '../directory'
import {
  ProfileExplorer,
  type ProfileEntity,
  type ProfileAxis,
} from '../components/ProfileExplorer'
import { Crest, Podium, ValueBar } from '../components/ui'
import {
  featureLabel,
  formatRankingValue,
  initials,
  rankedStatValue,
  type ValueMode,
} from '../format'
import type { SectionView } from '../sections'
import { tierOf, type Tier } from '../tiers'
import { curateTeamStats, isLowerBetter, TEAM_PIZZA } from '../stats'
import type {
  ClubRankingResponse,
  PlayerCollection,
  TeamRankingFeature,
  TeamSeasonStats,
} from '../types'

/** Valeur de l'effectif : somme des valeurs marchandes des joueurs actuellement au club. */
const SQUAD_VALUE_FEATURE: TeamRankingFeature = {
  key: 'squad:market_value',
  label: 'Valeur de l’effectif',
  category: 'Effectif',
  unit: 'money',
}

const TEAM_RANKING_SUMMARY_FEATURES: TeamRankingFeature[] = [
  { key: 'summary:points', label: 'Points', category: 'Bilan de saison' },
  { key: 'summary:wins', label: 'Victoires', category: 'Bilan de saison' },
  { key: 'summary:draws', label: 'Matchs nuls', category: 'Bilan de saison' },
  {
    key: 'summary:losses',
    label: 'Défaites',
    category: 'Bilan de saison',
    lowerIsBetter: true,
  },
  {
    key: 'summary:goals_for',
    label: 'Buts marqués',
    category: 'Bilan de saison',
  },
  {
    key: 'summary:goals_against',
    label: 'Buts encaissés',
    category: 'Bilan de saison',
    lowerIsBetter: true,
  },
  // Efficacité : buts marqués face à la qualité des occasions (xG)
  {
    key: 'summary:goals_minus_xg',
    label: 'Buts − xG (surperformance)',
    category: 'Efficacité (buts vs xG)',
  },
  {
    key: 'summary:xg_minus_goals',
    label: 'xG − buts (sous-performance)',
    category: 'Efficacité (buts vs xG)',
  },
]

/** xG de la saison (cumul) et par match, lus dans les stats d'attaque du club. */
function teamXg(team: TeamSeasonStats) {
  const stat = team.groups
    .find((group) => group.key === 'attack')
    ?.stats.find((item) => item.key === 'expected_goals')
  return stat ? { perMatch: stat.value, season: stat.season_total } : null
}

function getTeamRankingValue(
  team: TeamSeasonStats,
  feature: TeamRankingFeature,
  mode: ValueMode,
  squadValue: (id: string) => number | null = () => null,
): number | null {
  if (feature.key === SQUAD_VALUE_FEATURE.key) return squadValue(team.team_id)
  if (
    feature.key === 'summary:goals_minus_xg' ||
    feature.key === 'summary:xg_minus_goals'
  ) {
    const xg = teamXg(team)
    if (!xg || team.matches_with_scores === 0) return null
    const goals =
      mode === 'season' ? team.goals_for : team.goals_for / team.matches_with_scores
    const expected = mode === 'season' ? xg.season : xg.perMatch
    if (expected === null) return null
    const gap = goals - expected
    return Math.round((feature.key === 'summary:goals_minus_xg' ? gap : -gap) * 100) / 100
  }
  if (feature.key.startsWith('summary:')) {
    const summaryValues: Record<string, number> = {
      points: team.points,
      wins: team.wins,
      draws: team.draws,
      losses: team.losses,
      goals_for: team.goals_for,
      goals_against: team.goals_against,
    }
    const value = summaryValues[feature.key.slice('summary:'.length)]
    return value === undefined || team.matches_with_scores === 0
      ? null
      : mode === 'season'
        ? value
        : value / team.matches_with_scores
  }

  const [, groupKey, statKey] = feature.key.split(':')
  const stat = team.groups
    .find((group) => group.key === groupKey)
    ?.stats.find((item) => item.key === statKey)
  return rankedStatValue(stat, mode)
}

export function ClubRankingPage({
  collection,
  view,
  tier,
  focus,
  search,
  recents,
  onOpen,
  onAsk,
  compareRequest,
  onCompare,
}: {
  collection: PlayerCollection
  view: SectionView
  tier: Tier
  focus?: { id: string; nonce: number }
  /** Recherche du portrait : tous niveaux. */
  search: ProfileEntity[]
  recents: DirectoryEntry[]
  onOpen: OpenPortrait
  onAsk: AskAssistant
  /** Sélection demandée pour Comparer (lien partagé). */
  compareRequest?: { ids: string[]; nonce: number }
  /** Sélection affichée dans Comparer, à écrire dans l'adresse. */
  onCompare?: (ids: string[]) => void
}) {
  const { data, error, loading, reload } = useApi<ClubRankingResponse>(
    urls.clubRanking(tier),
  )
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [selectedRankingFeature, setSelectedRankingFeature] = useState('summary:points')
  const [xKey, setXKey] = useState('stat:attack:expected_goals')
  const [yKey, setYKey] = useState('summary:goals_for')
  const [mode, setMode] = useState<ValueMode>('per_90')
  const [selectedClubLeagueKey, setSelectedClubLeagueKey] = useState('')
  const clubRanking = useMemo(
    () =>
      data && {
        ...data,
        teams: data.teams.map((team) => ({
          ...team,
          groups: curateTeamStats(team.groups),
        })),
      },
    [data],
  )

  const rankingFeatures = useMemo(() => {
    const featuresByKey = new Map<string, TeamRankingFeature>()
    for (const team of clubRanking?.teams ?? []) {
      for (const group of team.groups) {
        for (const stat of group.stats) {
          const key = `stat:${group.key}:${stat.key}`
          if (featuresByKey.has(key)) continue
          featuresByKey.set(key, {
            key,
            label: stat.label,
            category: group.label,
            unit: stat.unit,
            lowerIsBetter: isLowerBetter(stat.key),
          })
        }
      }
    }
    return [
      ...TEAM_RANKING_SUMMARY_FEATURES,
      SQUAD_VALUE_FEATURE,
      ...featuresByKey.values(),
    ]
  }, [clubRanking])

  const activeRankingFeature =
    rankingFeatures.find((feature) => feature.key === selectedRankingFeature) ??
    TEAM_RANKING_SUMMARY_FEATURES[0]

  // Valeur de l'effectif : chaque joueur compte pour son club actuel
  const squadValues = useMemo(() => {
    const players = new Map(
      collection.leagues.flatMap((league) => league.players).map((p) => [p.id, p]),
    )
    const totals = new Map<string, number>()
    for (const player of players.values()) {
      const club = player.current_team_id ?? player.team_id
      const value = player.profile?.market_value_eur
      if (club && value) totals.set(club, (totals.get(club) ?? 0) + value)
    }
    return totals
  }, [collection])
  const squadValue = useCallback(
    (id: string) => squadValues.get(id) ?? null,
    [squadValues],
  )

  const leagueTeams = useMemo(
    () =>
      (clubRanking?.teams ?? []).filter(
        (team) => !selectedClubLeagueKey || team.league_key === selectedClubLeagueKey,
      ),
    [clubRanking, selectedClubLeagueKey],
  )
  const findFeature = (key: string) =>
    rankingFeatures.find((feature) => feature.key === key) ?? rankingFeatures[0]
  const xFeature = findFeature(xKey)
  const yFeature = findFeature(yKey)
  const chartPoints = useMemo(
    () =>
      leagueTeams.flatMap((team) => {
        const x = getTeamRankingValue(team, xFeature, mode, squadValue)
        const y = getTeamRankingValue(team, yFeature, mode, squadValue)
        if (x === null || y === null) return []
        return [
          {
            id: team.team_id,
            name: team.team_name,
            detail:
              collection.leagues.find((league) => league.key === team.league_key)?.name ??
              team.league_key,
            imageUrl: team.image_url,
            fallback: initials(team.team_name),
            x,
            y,
          },
        ]
      }),
    [collection, leagueTeams, mode, xFeature, yFeature, squadValue],
  )

  const rankedClubs = useMemo(
    () =>
      leagueTeams
        .map((team) => ({
          team,
          value: getTeamRankingValue(team, activeRankingFeature, mode, squadValue),
        }))
        .filter(
          (entry): entry is { team: TeamSeasonStats; value: number } =>
            entry.value !== null && Number.isFinite(entry.value),
        )
        .sort((a, b) => {
          const difference = a.value - b.value
          return activeRankingFeature.lowerIsBetter
            ? difference || a.team.team_name.localeCompare(b.team.team_name, 'fr')
            : -difference || a.team.team_name.localeCompare(b.team.team_name, 'fr')
        }),
    [activeRankingFeature, leagueTeams, mode, squadValue],
  )

  const axis = (feature: TeamRankingFeature) => ({
    label: featureLabel(feature, mode, 'par match'),
    lowerIsBetter: feature.lowerIsBetter,
    format: (value: number) => formatRankingValue(value, feature),
  })
  const activeLabel = featureLabel(activeRankingFeature, mode, 'par match')
  const maxClubValue = rankedClubs.reduce((max, { value }) => Math.max(max, value), 0)

  function leagueName(key: string) {
    return collection.leagues.find((league) => league.key === key)?.name ?? key
  }

  const teamsById = useMemo(
    () => new Map((clubRanking?.teams ?? []).map((team) => [team.team_id, team])),
    [clubRanking],
  )
  const profileEntities = useMemo(
    () =>
      (clubRanking?.teams ?? []).map((team) => ({
        id: team.team_id,
        name: team.team_name,
        detail:
          collection.leagues.find((league) => league.key === team.league_key)?.name ??
          team.league_key,
        imageUrl:
          team.image_url ??
          collection.leagues
            .flatMap((league) => league.teams)
            .find((item) => item.id === team.team_id)?.image_url ??
          null,
        fallback: initials(team.team_name),
        cohort: 'all',
        inCohort: true,
      })),
    [clubRanking, collection],
  )
  const profileAxes = useMemo<ProfileAxis[]>(
    () =>
      TEAM_PIZZA.flatMap(({ key, label }) => {
        const feature = rankingFeatures.find((item) => item.key === key)
        return feature
          ? [
              {
                key,
                label,
                lowerIsBetter: feature.lowerIsBetter,
                format: (value: number) => formatRankingValue(value, feature),
              },
            ]
          : []
      }),
    [rankingFeatures],
  )
  const axesFor = useCallback(() => profileAxes, [profileAxes])
  const profileValue = useCallback(
    (id: string, key: string) => {
      const team = teamsById.get(id)
      const feature = rankingFeatures.find((item) => item.key === key)
      return team && feature
        ? getTeamRankingValue(team, feature, 'per_90', squadValue)
        : null
    },
    [rankingFeatures, teamsById, squadValue],
  )

  const portraitInitialId = [...(clubRanking?.teams ?? [])].sort(
    (a, b) => b.points - a.points,
  )[0]?.team_id

  const profile = clubRanking ? (
    <ProfileExplorer
      focus={focus}
      request={compareRequest}
      onSelection={onCompare}
      entities={profileEntities}
      initialId={portraitInitialId}
      axesFor={axesFor}
      valueOf={profileValue}
      cohortText={(_, size) =>
        `Centiles calculés sur les ${size} clubs ${tierOf(tier).of}, valeurs par match.`
      }
      noun={{ one: 'du club', search: 'un club' }}
    />
  ) : null

  return (
    <>
      <Activity mode={view === 'portrait' ? 'visible' : 'hidden'}>
        {clubRanking && (
          <PortraitPanel
            kind="club"
            entities={profileEntities}
            search={search}
            recents={recents}
            onAsk={onAsk}
            initialId={portraitInitialId}
            focus={focus}
            onOpen={onOpen}
          />
        )}
      </Activity>
      <Activity mode={view === 'profile' ? 'visible' : 'hidden'}>{profile}</Activity>
      {(view === 'ranking' || view === 'chart') && (
        <section className="club-ranking-panel" aria-label="Classement des clubs">
          <div
            className={`club-ranking-toolbar is-collapsible ${filtersOpen ? 'is-open' : ''}`}
          >
            {/* Sur téléphone, les filtres se replient pour laisser la place aux résultats. */}
            <button
              type="button"
              className="toolbar-toggle"
              aria-expanded={filtersOpen}
              onClick={() => setFiltersOpen((open) => !open)}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 6h16M7 12h10M10 18h4" />
              </svg>
              {filtersOpen ? 'Masquer les filtres' : 'Filtres et options'}
            </button>
            <label className="club-ranking-control">
              <span>Championnat</span>
              <select
                value={selectedClubLeagueKey}
                onChange={(event) => setSelectedClubLeagueKey(event.target.value)}
              >
                <option value="">Tous les championnats</option>
                {collection.leagues.map((league) => (
                  <option key={league.key} value={league.key}>
                    {league.name}
                  </option>
                ))}
              </select>
            </label>
            {view === 'ranking' ? (
              <FeatureSelect
                label="Classer par"
                features={rankingFeatures}
                value={activeRankingFeature.key}
                mode={mode}
                per="par match"
                onChange={setSelectedRankingFeature}
              />
            ) : (
              <>
                <FeatureSelect
                  label="Axe horizontal"
                  features={rankingFeatures}
                  value={xFeature.key}
                  mode={mode}
                  per="par match"
                  onChange={setXKey}
                />
                <FeatureSelect
                  label="Axe vertical"
                  features={rankingFeatures}
                  value={yFeature.key}
                  mode={mode}
                  per="par match"
                  onChange={setYKey}
                />
              </>
            )}
            {/* Deuxième ligne : réglages d\'affichage et nombre de résultats */}
            <span className="toolbar-break" aria-hidden="true" />
            <ModeSwitch mode={mode} onChange={setMode} perLabel="Par match" />
            <span className="club-ranking-scope">
              {(view === 'ranking' ? rankedClubs : chartPoints).length} club
              {(view === 'ranking' ? rankedClubs : chartPoints).length > 1 ? 's' : ''}
            </span>
          </div>

          {loading ? (
            <div className="club-ranking-message" aria-live="polite">
              <span className="loader" />
              <p>Chargement des statistiques des clubs…</p>
            </div>
          ) : error ? (
            <div className="club-ranking-message" role="alert">
              <p>{error}</p>
              <button className="retry-button" type="button" onClick={reload}>
                Réessayer
              </button>
            </div>
          ) : clubRanking?.teams.length === 0 ? (
            <div className="club-ranking-message">
              <p>Aucune statistique de club disponible pour cette saison.</p>
            </div>
          ) : (view === 'ranking' ? rankedClubs : chartPoints).length === 0 ? (
            <div className="club-ranking-message">
              <p>Aucune valeur disponible pour cette statistique.</p>
            </div>
          ) : view === 'chart' ? (
            <ScatterChart
              points={chartPoints}
              x={axis(xFeature)}
              y={axis(yFeature)}
              searchLabel="Repérer un club"
              onPick={(id) => onOpen('club', id)}
            />
          ) : (
            <>
              <Podium
                label={activeLabel}
                onPick={(id) => onOpen('club', id)}
                entries={rankedClubs.slice(0, 3).map(({ team, value }) => ({
                  id: team.team_id,
                  name: team.team_name,
                  detail: leagueName(team.league_key) ?? '',
                  imageUrl: team.image_url,
                  fallback: initials(team.team_name),
                  value: formatRankingValue(value, activeRankingFeature),
                }))}
              />
              <div className="club-ranking-table-wrap">
                <table className="club-ranking-table">
                  <thead>
                    <tr>
                      <th scope="col">Rang</th>
                      <th scope="col">Club</th>
                      <th scope="col">Championnat</th>
                      {activeRankingFeature.key !== SQUAD_VALUE_FEATURE.key && (
                        <th scope="col" className="club-ranking-squad">
                          Valeur de l’effectif
                        </th>
                      )}
                      <th scope="col" className="club-ranking-value-heading">
                        {activeLabel}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rankedClubs.map(({ team, value }, index) => (
                      <tr
                        key={`${team.league_key}-${team.team_id}`}
                        className="is-link"
                        {...preload('club', team.team_id)}
                        onClick={() => onOpen('club', team.team_id)}
                      >
                        <td className="club-ranking-rank">{index + 1}</td>
                        <th scope="row">
                          <button
                            type="button"
                            className="ranking-entity ranking-link"
                            onClick={(event) => {
                              event.stopPropagation()
                              onOpen('club', team.team_id)
                            }}
                          >
                            <Crest
                              className="ranking-entity-icon"
                              imageUrl={team.image_url}
                              fallback={initials(team.team_name)}
                            />
                            {team.team_name}
                          </button>
                        </th>
                        <td>{leagueName(team.league_key)}</td>
                        {activeRankingFeature.key !== SQUAD_VALUE_FEATURE.key && (
                          <td className="club-ranking-squad">
                            {squadValues.has(team.team_id)
                              ? formatEuros(squadValues.get(team.team_id) ?? 0)
                              : '—'}
                          </td>
                        )}
                        <td className="club-ranking-value">
                          {formatRankingValue(value, activeRankingFeature)}
                          <ValueBar value={value} max={maxClubValue} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}
    </>
  )
}
