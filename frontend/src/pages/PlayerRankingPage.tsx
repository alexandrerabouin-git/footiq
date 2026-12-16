import { Activity, useCallback, useMemo, useState, type CSSProperties } from 'react'
import { urls, useApi } from '../api'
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
import { RangeFilter } from '../components/RangeFilter'
import { inRange, isLimited, NO_LIMIT } from '../range'
import { Crest, Podium, ValueBar } from '../components/ui'
import { DEFAULT_PLAYING_TIME, PLAYING_TIME_STEP } from '../config'
import {
  formatNumber,
  formatRankingValue,
  featureLabel,
  initials,
  percentileColor,
  rankedStatValue,
  type ValueMode,
} from '../format'
import { playsAt, POSITION_GROUPS, positionText } from '../positions'
import type { SectionView } from '../sections'
import { tierOf, type Tier } from '../tiers'
import { age, formatEuros } from '../profile'
import {
  curatePlayerStats,
  withFinishingDelta,
  isLowerBetter,
  playerStatOrder,
  type SeasonStat,
} from '../stats'
import type {
  KeyStatsTable,
  PlayerCollection,
  PlayerProfile,
  PlayerRankingResponse,
  PlayerRankingRow,
  TeamRankingFeature,
} from '../types'

const ROWS_STEP = 100

/** Indice FootIQ : moyenne pondérée des centiles sur les stats clés du poste (sur 100). */
const INDEX_FEATURE: TeamRankingFeature = {
  key: 'index:overall',
  label: 'Indice FootIQ',
  category: 'Synthèse',
  unit: 'total',
}

function getPlayerRankingValue(
  player: PlayerRankingRow,
  feature: TeamRankingFeature,
  mode: ValueMode,
  indexOf: (id: string) => number | null,
): number | null {
  if (feature.key === INDEX_FEATURE.key) return indexOf(player.player_id)
  const [, groupKey, statKey] = feature.key.split(':')
  const stat = player.groups
    .find((group) => group.key === groupKey)
    ?.stats.find((item) => item.key === statKey)
  return rankedStatValue(stat, mode)
}

function IndexPill({ value }: { value: number | null }) {
  if (value === null) return <span className="index-pill is-empty">—</span>
  return (
    <span
      className="index-pill"
      style={{ '--pill': percentileColor(value) } as CSSProperties}
    >
      {value}
    </span>
  )
}

function ageText(profile: PlayerProfile | null | undefined) {
  return profile?.date_of_birth ? String(age(profile.date_of_birth)) : '—'
}

function valueText(profile: PlayerProfile | null | undefined) {
  return profile?.market_value_eur ? formatEuros(profile.market_value_eur) : '—'
}

function minutesText(player: PlayerRankingRow) {
  return `${formatNumber(player.minutes_played)} (${formatNumber(player.playing_time_pct ?? 0)} %)`
}

export function PlayerRankingPage({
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
  /** Sélection demandée pour Comparer (lien partagé, liste de suivi). */
  compareRequest?: { ids: string[]; nonce: number }
  /** Sélection affichée dans Comparer, à écrire dans l'adresse. */
  onCompare?: (ids: string[]) => void
}) {
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [selectedPlayerRankingFeature, setSelectedPlayerRankingFeature] =
    useState('stat:finishing:goals')
  const [xKey, setXKey] = useState('stat:finishing:expected_goals')
  const [yKey, setYKey] = useState('stat:finishing:goals')
  const [mode, setMode] = useState<ValueMode>('per_90')
  const [selectedPlayerLeagueKey, setSelectedPlayerLeagueKey] = useState('')
  const [selectedPlayerPositions, setSelectedPlayerPositions] = useState<string[]>([])
  const [minPlayingTime, setMinPlayingTime] = useState(DEFAULT_PLAYING_TIME)
  const [ageRange, setAgeRange] = useState(NO_LIMIT)
  const [valueRange, setValueRange] = useState(NO_LIMIT)
  const [visibleRows, setVisibleRows] = useState(ROWS_STEP)
  const [moreFilters, setMoreFilters] = useState(false)
  const {
    data: playerRanking,
    error,
    loading,
    reload,
  } = useApi<PlayerRankingResponse>(urls.playerRanking(tier))
  const { data: keyStats } = useApi<KeyStatsTable>(urls.playerKeyStats(tier))
  const indexOf = useCallback(
    (id: string) => keyStats?.players[id]?.index ?? null,
    [keyStats],
  )

  const rankingPlayersById = useMemo(
    () =>
      new Map(
        collection.leagues
          .flatMap((league) => league.players)
          .map((player) => [player.id, player]),
      ),
    [collection],
  )
  const curatedPlayers = useMemo(
    () =>
      (playerRanking?.players ?? []).map((player) => ({
        ...player,
        groups: withFinishingDelta(
          curatePlayerStats(
            player.groups,
            rankingPlayersById.get(player.player_id)?.position_category === 'Gardien',
          ),
        ).map((group) => ({
          ...group,
          stats: group.stats.map((stat): SeasonStat =>
            stat.key === 'minutes_played'
              ? { ...stat, value: player.minutes_played }
              : stat,
          ),
        })),
      })),
    [playerRanking, rankingPlayersById],
  )
  const playerRankingFeatures = useMemo(() => {
    const featuresByKey = new Map<string, TeamRankingFeature>()
    for (const player of curatedPlayers) {
      for (const group of player.groups) {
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
      INDEX_FEATURE,
      ...[...featuresByKey.values()].sort(
        (a, b) => playerStatOrder(a.key) - playerStatOrder(b.key),
      ),
    ]
  }, [curatedPlayers])

  const activePlayerRankingFeature = useMemo<TeamRankingFeature>(
    () =>
      playerRankingFeatures.find(
        (feature) => feature.key === selectedPlayerRankingFeature,
      ) ??
      playerRankingFeatures[0] ?? {
        key: 'stat:finishing:goals',
        label: 'Buts',
        category: 'Finition',
        unit: 'per_90',
      },
    [playerRankingFeatures, selectedPlayerRankingFeature],
  )

  const rankingTeamsById = useMemo(
    () =>
      new Map(
        collection.leagues
          .flatMap((league) => league.teams)
          .map((team) => [team.id, team]),
      ),
    [collection],
  )
  const eligiblePlayers = useMemo(
    () =>
      curatedPlayers
        .filter(
          (player) =>
            !selectedPlayerLeagueKey ||
            player.current_league_key === selectedPlayerLeagueKey,
        )
        .filter((player) => (player.playing_time_pct ?? 0) >= minPlayingTime)
        .filter((player) => {
          const profile = rankingPlayersById.get(player.player_id)?.profile
          const birth = profile?.date_of_birth
          const value = profile?.market_value_eur ?? null
          return (
            inRange(birth ? age(birth) : null, ageRange) &&
            inRange(value === null ? null : value / 1_000_000, valueRange)
          )
        })
        .filter((player) =>
          playsAt(rankingPlayersById.get(player.player_id), selectedPlayerPositions),
        ),
    [
      ageRange,
      curatedPlayers,
      minPlayingTime,
      rankingPlayersById,
      selectedPlayerLeagueKey,
      selectedPlayerPositions,
      valueRange,
    ],
  )
  const findFeature = (key: string) =>
    playerRankingFeatures.find((feature) => feature.key === key) ??
    activePlayerRankingFeature
  const xFeature = findFeature(xKey)
  const yFeature = findFeature(yKey)
  const chartPoints = useMemo(
    () =>
      eligiblePlayers.flatMap((player) => {
        const x = getPlayerRankingValue(player, xFeature, mode, indexOf)
        const y = getPlayerRankingValue(player, yFeature, mode, indexOf)
        if (x === null || y === null) return []
        return [
          {
            id: player.player_id,
            name: player.player_name,
            detail: positionText(rankingPlayersById.get(player.player_id)),
            club: player.team_name
              ? { name: player.team_name, imageUrl: player.team_image_url }
              : undefined,
            imageUrl: player.image_url,
            fallback: initials(player.player_name),
            x,
            y,
          },
        ]
      }),
    [eligiblePlayers, mode, rankingPlayersById, xFeature, yFeature, indexOf],
  )
  const rankedPlayers = useMemo(
    () =>
      eligiblePlayers
        .map((player) => ({
          player,
          value: getPlayerRankingValue(player, activePlayerRankingFeature, mode, indexOf),
        }))
        .filter(
          (entry): entry is { player: PlayerRankingRow; value: number } =>
            entry.value !== null && Number.isFinite(entry.value),
        )
        .sort((a, b) => {
          const difference = a.value - b.value
          return activePlayerRankingFeature.lowerIsBetter
            ? difference || a.player.player_name.localeCompare(b.player.player_name, 'fr')
            : -difference ||
                a.player.player_name.localeCompare(b.player.player_name, 'fr')
        }),
    [activePlayerRankingFeature, eligiblePlayers, mode, indexOf],
  )

  const axis = (feature: TeamRankingFeature) => ({
    label: featureLabel(feature, mode),
    lowerIsBetter: feature.lowerIsBetter,
    format: (value: number) => formatRankingValue(value, feature),
  })
  const activeLabel = featureLabel(activePlayerRankingFeature, mode)
  const maxPlayerValue = rankedPlayers.reduce((max, { value }) => Math.max(max, value), 0)

  function leagueName(key: string | null) {
    return collection.leagues.find((league) => league.key === key)?.name ?? key
  }

  function positionCheckbox(position: string) {
    return (
      <input
        type="checkbox"
        checked={selectedPlayerPositions.includes(position)}
        onChange={(event) =>
          setSelectedPlayerPositions((selected) =>
            event.target.checked
              ? [...selected, position]
              : selected.filter((item) => item !== position),
          )
        }
      />
    )
  }

  function getRankedPlayerTeam(player: PlayerRankingRow) {
    const rosterPlayer = rankingPlayersById.get(player.player_id)
    const teamId = rosterPlayer ? rosterPlayer.current_team_id : player.team_id
    const team = teamId ? rankingTeamsById.get(teamId) : undefined
    const matchesCurrent = player.team_id === teamId
    return {
      name: team?.name ?? (matchesCurrent ? player.team_name : null),
      imageUrl: team?.image_url ?? (matchesCurrent ? player.team_image_url : null),
    }
  }

  const statValues = useMemo(
    () =>
      new Map(
        curatedPlayers.map((player) => [
          player.player_id,
          new Map(
            player.groups.flatMap((group) =>
              group.stats.map((stat) => [stat.key, stat] as const),
            ),
          ),
        ]),
      ),
    [curatedPlayers],
  )
  // Stats clés pondérées par poste et centiles (ajustés au contexte) : calculés par le backend,
  // pour que l'onglet Profil et le Portrait affichent les mêmes chiffres.
  const profileEntities = useMemo(
    () =>
      [...curatedPlayers]
        .sort((a, b) => b.minutes_played - a.minutes_played)
        .flatMap((player) => {
          const roster = rankingPlayersById.get(player.player_id)
          const cohort = keyStats?.players[player.player_id]?.group
          if (!cohort) return []
          const team = getRankedPlayerTeam(player)
          return [
            {
              id: player.player_id,
              name: player.player_name,
              detail: `${positionText(roster)} · ${team.name ?? '—'}`,
              imageUrl: player.image_url,
              fallback: initials(player.player_name),
              cohort,
              inCohort: (player.playing_time_pct ?? 0) >= DEFAULT_PLAYING_TIME,
            },
          ]
        }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [curatedPlayers, rankingPlayersById, rankingTeamsById, keyStats],
  )
  const axesFor = useCallback(
    (cohort: string): ProfileAxis[] =>
      (keyStats?.groups[cohort]?.stats ?? []).map(({ key, label, adjusted }) => {
        const feature = playerRankingFeatures.find((item) => item.key.endsWith(`:${key}`))
        return {
          key,
          label: `${label}${adjusted ? ' *' : ''}`,
          lowerIsBetter: isLowerBetter(key),
          format: (value: number) =>
            feature ? formatRankingValue(value, feature) : formatNumber(value, 2),
        }
      }),
    [playerRankingFeatures, keyStats],
  )
  const profileValue = useCallback(
    (id: string, key: string) =>
      keyStats?.players[id]?.stats[key]?.[0] ??
      statValues.get(id)?.get(key)?.value ??
      null,
    [statValues, keyStats],
  )
  const profilePercentile = useCallback(
    (id: string, key: string) => keyStats?.players[id]?.stats[key]?.[1] ?? null,
    [keyStats],
  )

  // Joueur affiché par défaut : un titulaire qui joue encore dans ce niveau
  // (un joueur transféré en cours de saison est rattaché à son nouveau championnat).
  const tierLeagues = new Set(collection.leagues.map((league) => league.key))
  const portraitInitialId = [...curatedPlayers]
    .filter(
      (player) =>
        rankingPlayersById.get(player.player_id)?.position_category !== 'Gardien' &&
        (!player.current_league_key || tierLeagues.has(player.current_league_key)),
    )
    .sort((a, b) => b.minutes_played - a.minutes_played)[0]?.player_id

  const profile =
    playerRanking && keyStats ? (
      <ProfileExplorer
        focus={focus}
        request={compareRequest}
        onSelection={onCompare}
        entities={profileEntities}
        initialId={portraitInitialId}
        axesFor={axesFor}
        valueOf={profileValue}
        percentileOf={profilePercentile}
        cohortText={(cohort) =>
          `Stats clés du poste. Centiles par 90 min face aux ${keyStats?.groups[cohort]?.size ?? ''} ${keyStats?.groups[cohort]?.plural ?? 'joueurs'} ${tierOf(tier).of} ayant joué au moins ${DEFAULT_PLAYING_TIME} % des minutes de leur club. * : ajusté à la possession de l’équipe.`
        }
        noun={{ one: 'du joueur', search: 'un joueur' }}
      />
    ) : null

  return (
    <>
      <Activity mode={view === 'portrait' ? 'visible' : 'hidden'}>
        {playerRanking && (
          <PortraitPanel
            kind="player"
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
        <section className="club-ranking-panel" aria-label="Classement des joueurs">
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
                value={selectedPlayerLeagueKey}
                onChange={(event) => setSelectedPlayerLeagueKey(event.target.value)}
              >
                <option value="">Tous les championnats</option>
                {collection.leagues.map((league) => (
                  <option key={league.key} value={league.key}>
                    {league.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="club-ranking-control position-filter-control">
              <span>Postes</span>
              <details>
                <summary>
                  {selectedPlayerPositions.length === 0
                    ? 'Tous les postes'
                    : selectedPlayerPositions.length === 1
                      ? (POSITION_GROUPS.find(
                          ({ category }) => category === selectedPlayerPositions[0],
                        )?.label ?? selectedPlayerPositions[0])
                      : `${selectedPlayerPositions.length} choix`}
                </summary>
                <div className="position-filter-options">
                  {POSITION_GROUPS.map(({ category, label, roles }) =>
                    category === null ? null : (
                      <fieldset key={category}>
                        <label className="position-category">
                          {positionCheckbox(category)}
                          <span>{label}</span>
                        </label>
                        {roles.map((role) => (
                          <label className="position-role" key={role}>
                            {positionCheckbox(role)}
                            <span>{role}</span>
                          </label>
                        ))}
                      </fieldset>
                    ),
                  )}
                  <button
                    type="button"
                    disabled={selectedPlayerPositions.length === 0}
                    onClick={() => setSelectedPlayerPositions([])}
                  >
                    Effacer la sélection
                  </button>
                </div>
              </details>
            </div>
            <label className="club-ranking-control">
              <span className="slider-label">
                Temps de jeu minimum
                <output>{minPlayingTime === 0 ? 'Aucun' : `${minPlayingTime} %`}</output>
              </span>
              <input
                className="slider"
                type="range"
                min={0}
                max={100}
                step={PLAYING_TIME_STEP}
                value={minPlayingTime}
                aria-label="Temps de jeu minimum, en pourcentage des minutes du club"
                aria-valuetext={
                  minPlayingTime === 0 ? 'Aucun minimum' : `${minPlayingTime} %`
                }
                style={{ '--filled': `${minPlayingTime}%` } as CSSProperties}
                onChange={(event) => setMinPlayingTime(event.target.valueAsNumber)}
              />
            </label>
            {view === 'ranking' ? (
              <FeatureSelect
                label="Classer par"
                features={playerRankingFeatures}
                value={activePlayerRankingFeature.key}
                mode={mode}
                onChange={setSelectedPlayerRankingFeature}
              />
            ) : (
              <>
                <FeatureSelect
                  label="Axe horizontal"
                  features={playerRankingFeatures}
                  value={xFeature.key}
                  mode={mode}
                  onChange={setXKey}
                />
                <FeatureSelect
                  label="Axe vertical"
                  features={playerRankingFeatures}
                  value={yFeature.key}
                  mode={mode}
                  onChange={setYKey}
                />
              </>
            )}
            {/* Deuxième ligne : réglages d\'affichage et nombre de résultats */}
            <span className="toolbar-break" aria-hidden="true" />
            <ModeSwitch mode={mode} onChange={setMode} />
            <button
              className={`more-filters ${moreFilters ? 'open' : ''}`}
              type="button"
              aria-expanded={moreFilters}
              onClick={() => setMoreFilters((open) => !open)}
            >
              Âge et valeur
              {(isLimited(ageRange) || isLimited(valueRange)) && (
                <span className="filter-dot" />
              )}
            </button>
            <span className="club-ranking-scope">
              {(view === 'ranking' ? rankedPlayers : chartPoints).length} joueur
              {(view === 'ranking' ? rankedPlayers : chartPoints).length > 1 ? 's' : ''}
            </span>
            {moreFilters && (
              <div className="extra-filters">
                <RangeFilter
                  label="Âge"
                  range={ageRange}
                  onChange={setAgeRange}
                  step={1}
                />
                <RangeFilter
                  label="Valeur marchande (M€)"
                  range={valueRange}
                  onChange={setValueRange}
                  step={0.5}
                />
                {(isLimited(ageRange) || isLimited(valueRange)) && (
                  <button
                    className="clear-filters"
                    type="button"
                    onClick={() => {
                      setAgeRange(NO_LIMIT)
                      setValueRange(NO_LIMIT)
                    }}
                  >
                    Réinitialiser
                  </button>
                )}
              </div>
            )}
          </div>

          {loading ? (
            <div className="club-ranking-message" aria-live="polite">
              <span className="loader" />
              <p>Chargement des statistiques des joueurs…</p>
            </div>
          ) : error ? (
            <div className="club-ranking-message" role="alert">
              <p>{error}</p>
              <button className="retry-button" type="button" onClick={reload}>
                Réessayer
              </button>
            </div>
          ) : playerRanking?.players.length === 0 ? (
            <div className="club-ranking-message">
              <p>Aucune statistique de joueur disponible pour cette saison.</p>
            </div>
          ) : (view === 'ranking' ? rankedPlayers : chartPoints).length === 0 ? (
            <div className="club-ranking-message">
              <p>Aucun joueur ne correspond à ces filtres pour cette statistique.</p>
            </div>
          ) : view === 'chart' ? (
            <ScatterChart
              points={chartPoints}
              x={axis(xFeature)}
              y={axis(yFeature)}
              people
              searchLabel="Repérer un joueur"
              onPick={(id) => onOpen('player', id)}
            />
          ) : (
            <>
              <Podium
                round
                label={activeLabel}
                onPick={(id) => onOpen('player', id)}
                entries={rankedPlayers.slice(0, 3).map(({ player, value }) => {
                  const team = getRankedPlayerTeam(player)
                  return {
                    id: player.player_id,
                    name: player.player_name,
                    detail: team.name ?? '—',
                    detailImageUrl: team.imageUrl,
                    imageUrl: player.image_url,
                    fallback: initials(player.player_name),
                    value: formatRankingValue(value, activePlayerRankingFeature),
                  }
                })}
              />
              <div className="club-ranking-table-wrap">
                <table className="club-ranking-table">
                  <thead>
                    <tr>
                      <th scope="col">Rang</th>
                      <th scope="col">Joueur</th>
                      <th scope="col">Poste</th>
                      <th scope="col">Club</th>
                      <th scope="col">Championnat</th>
                      <th scope="col">Âge</th>
                      <th scope="col">Valeur</th>
                      <th scope="col">Minutes</th>
                      <th scope="col" title="Indice FootIQ, sur 100">
                        Indice
                      </th>
                      <th scope="col" className="club-ranking-value-heading">
                        {activeLabel}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rankedPlayers
                      .slice(0, visibleRows)
                      .map(({ player, value }, index) => {
                        const rosterPlayer = rankingPlayersById.get(player.player_id)
                        const profile = rosterPlayer?.profile
                        const { name: teamName, imageUrl: teamImageUrl } =
                          getRankedPlayerTeam(player)
                        return (
                          <tr
                            key={player.player_id}
                            className="is-link"
                            onClick={() => onOpen('player', player.player_id)}
                          >
                            <td className="club-ranking-rank">{index + 1}</td>
                            <th scope="row">
                              <button
                                type="button"
                                className="ranking-entity ranking-link"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  onOpen('player', player.player_id)
                                }}
                              >
                                <Crest
                                  className="ranking-entity-icon ranking-player-icon"
                                  imageUrl={player.image_url}
                                  fallback={initials(player.player_name)}
                                />
                                {player.player_name}
                              </button>
                            </th>
                            <td>{positionText(rosterPlayer)}</td>
                            <td>
                              {teamName ? (
                                <span className="ranking-entity">
                                  <Crest
                                    className="ranking-entity-icon"
                                    imageUrl={teamImageUrl}
                                    fallback={initials(teamName)}
                                  />
                                  {teamName}
                                </span>
                              ) : (
                                '—'
                              )}
                            </td>
                            <td>{leagueName(player.current_league_key) ?? '—'}</td>
                            <td>{ageText(profile)}</td>
                            <td className="ranking-amount">{valueText(profile)}</td>
                            <td className="ranking-amount">{minutesText(player)}</td>
                            <td>
                              <IndexPill value={indexOf(player.player_id)} />
                            </td>
                            <td className="club-ranking-value">
                              {formatRankingValue(value, activePlayerRankingFeature)}
                              <ValueBar value={value} max={maxPlayerValue} />
                            </td>
                          </tr>
                        )
                      })}
                  </tbody>
                </table>
                {rankedPlayers.length > visibleRows && (
                  <button
                    className="show-more"
                    type="button"
                    onClick={() => setVisibleRows((rows) => rows + ROWS_STEP)}
                  >
                    Afficher {Math.min(ROWS_STEP, rankedPlayers.length - visibleRows)}{' '}
                    joueurs de plus
                  </button>
                )}
              </div>
            </>
          )}
        </section>
      )}
    </>
  )
}
