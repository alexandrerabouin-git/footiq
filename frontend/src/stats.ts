/**
 * Stats affichées dans l'application. Le backend renvoie tout ; ce catalogue
 * choisit, renomme et regroupe. Pour afficher une stat de plus, l'ajouter ici.
 */

/** `money` : valeur en euros (valeur marchande), affichée en M€ ou k€. */
export type StatUnit = 'per_90' | 'percent' | 'average' | 'total' | 'money'

export type SeasonStat = {
  key: string
  label: string
  aggregation: 'sum' | 'average' | 'fraction'
  unit?: StatUnit
  value: number
  total: number | null
  percentage: number | null
  /** Cumul de la saison, pour les volumes uniquement. */
  season_total: number | null
}

export type SeasonStatGroup = {
  key: string
  label: string
  stats: SeasonStat[]
}

type StatDefinition = {
  key: string
  label: string
  /** Groupe d'origine exact ; sinon n'importe quel groupe non avancé. */
  from?: string
  unit?: StatUnit
}

type Theme = { key: string; label: string; stats: StatDefinition[] }

const TEAM_THEMES: Theme[] = [
  {
    key: 'attack',
    label: 'Attaque',
    stats: [
      { key: 'expected_goals', label: 'xG' },
      { key: 'expected_goals_non_penalty', label: 'xG hors penalty' },
      { key: 'expected_goals_open_play', label: 'xG dans le jeu' },
      { key: 'expected_goals_set_play', label: 'xG sur coups de pied arrêtés' },
      { key: 'expected_goals_on_target', label: 'xG cadrés' },
      { key: 'total_shots', label: 'Tirs' },
      { key: 'ShotsOnTarget', label: 'Tirs cadrés' },
      { key: 'shots_inside_box', label: 'Tirs dans la surface' },
      { key: 'touches_opp_box', label: 'Touches dans la surface adverse' },
    ],
  },
  {
    key: 'creation',
    label: 'Création',
    stats: [
      { key: 'key_passes', label: 'Passes clés', from: 'team_advanced_passing' },
      {
        key: 'sca',
        label: 'Actions précédant un tir (SCA)',
        from: 'team_advanced_creation',
      },
      {
        key: 'xag',
        label: 'Passes décisives attendues (xA)',
        from: 'team_advanced_creation',
      },
      {
        key: 'passes_into_box',
        label: 'Passes dans la surface',
        from: 'team_advanced_passing',
      },
      { key: 'accurate_crosses', label: 'Centres réussis' },
    ],
  },
  {
    key: 'possession',
    label: 'Possession',
    stats: [
      {
        key: 'possession_pct',
        label: 'Possession',
        from: 'team_advanced_territory',
        unit: 'percent',
      },
      {
        key: 'pass_accuracy',
        label: 'Précision des passes',
        from: 'team_advanced_passing',
        unit: 'percent',
      },
      {
        key: 'passes_per_sequence',
        label: 'Passes par séquence',
        from: 'team_advanced_tempo',
        unit: 'average',
      },
      {
        key: 'progressive_passes',
        label: 'Passes progressives',
        from: 'team_advanced_passing',
      },
      {
        key: 'progressive_carries',
        label: 'Conduites progressives',
        from: 'team_advanced_carrying',
      },
      { key: 'dribbles_succeeded', label: 'Dribbles réussis' },
      {
        key: 'dispossessed',
        label: 'Ballons perdus sous pression',
        from: 'team_advanced_carrying',
      },
    ],
  },
  {
    key: 'territory',
    label: 'Territoire et style',
    stats: [
      {
        key: 'field_tilt',
        label: 'Domination territoriale (field tilt)',
        from: 'team_advanced_territory',
        unit: 'percent',
      },
      {
        key: 'final_third_entries',
        label: 'Entrées dans le dernier tiers',
        from: 'team_advanced_territory',
      },
      {
        key: 'box_entries',
        label: 'Entrées dans la surface',
        from: 'team_advanced_territory',
      },
      {
        key: 'direct_speed',
        label: 'Vitesse directe',
        from: 'team_advanced_tempo',
        unit: 'average',
      },
      { key: 'direct_attacks', label: 'Attaques directes', from: 'team_advanced_tempo' },
      {
        key: 'buildup_attacks',
        label: 'Attaques construites',
        from: 'team_advanced_tempo',
      },
    ],
  },
  {
    key: 'defence',
    label: 'Défense et pressing',
    stats: [
      {
        key: 'ppda',
        label: 'Passes adverses par action défensive (PPDA)',
        from: 'team_advanced_defending',
        unit: 'average',
      },
      {
        key: 'high_turnovers',
        label: 'Récupérations hautes',
        from: 'team_advanced_defending',
      },
      {
        key: 'counterpress_regains_5s',
        label: 'Récupérations en contre-pressing (5 s)',
        from: 'team_advanced_defending',
      },
      { key: 'matchstats.headers.tackles', label: 'Tacles' },
      { key: 'interceptions', label: 'Interceptions' },
      { key: 'aerials_won', label: 'Duels aériens gagnés' },
      { key: 'keeper_saves', label: 'Arrêts' },
    ],
  },
  {
    key: 'discipline',
    label: 'Discipline',
    stats: [
      { key: 'yellow_cards', label: 'Cartons jaunes' },
      { key: 'red_cards', label: 'Cartons rouges' },
    ],
  },
]

const PLAYER_THEMES: Theme[] = [
  {
    key: 'general',
    label: 'Général',
    stats: [
      { key: 'minutes_played', label: 'Minutes jouées', unit: 'total' },
    ],
  },
  {
    key: 'finishing',
    label: 'Finition',
    stats: [
      { key: 'goals', label: 'Buts' },
      { key: 'expected_goals', label: 'xG' },
      { key: 'expected_goals_non_penalty', label: 'xG hors penalty' },
      { key: 'expected_goals_on_target_variant', label: 'xG cadrés' },
      { key: 'total_shots', label: 'Tirs' },
      { key: 'ShotsOnTarget', label: 'Tirs cadrés' },
      { key: 'touches_opp_box', label: 'Touches dans la surface adverse' },
      { key: 'big_chance_missed_title', label: 'Grosses occasions manquées' },
    ],
  },
  {
    key: 'creation',
    label: 'Création',
    stats: [
      { key: 'assists', label: 'Passes décisives' },
      { key: 'expected_assists', label: 'Passes décisives attendues (xA)' },
      { key: 'xg_and_xa', label: 'xG + xA' },
      { key: 'key_passes', label: 'Passes clés', from: 'advanced_passing' },
      { key: 'sca', label: 'Actions précédant un tir (SCA)', from: 'advanced_creation' },
      { key: 'gca', label: 'Actions précédant un but (GCA)', from: 'advanced_creation' },
      { key: 'big_chance_created_team_title', label: 'Grosses occasions créées' },
      { key: 'accurate_crosses', label: 'Centres réussis' },
    ],
  },
  {
    key: 'passing',
    label: 'Passes',
    stats: [
      {
        key: 'pass_accuracy',
        label: 'Précision des passes',
        from: 'advanced_passing',
        unit: 'percent',
      },
      {
        key: 'progressive_passes',
        label: 'Passes progressives',
        from: 'advanced_passing',
      },
      { key: 'passes_into_final_third', label: 'Passes dans le dernier tiers' },
      {
        key: 'passes_into_box',
        label: 'Passes dans la surface',
        from: 'advanced_passing',
      },
      { key: 'long_balls_accurate', label: 'Longs ballons réussis' },
    ],
  },
  {
    key: 'carrying',
    label: 'Balle au pied',
    stats: [
      {
        key: 'progressive_carries',
        label: 'Conduites progressives',
        from: 'advanced_carrying',
      },
      {
        key: 'carries_into_box',
        label: 'Conduites dans la surface',
        from: 'advanced_carrying',
      },
      { key: 'take_ons', label: 'Dribbles tentés', from: 'advanced_carrying' },
      { key: 'take_ons_won', label: 'Dribbles réussis', from: 'advanced_carrying' },
      {
        key: 'dispossessed',
        label: 'Ballons perdus sous pression',
        from: 'advanced_carrying',
      },
      { key: 'was_fouled', label: 'Fautes obtenues' },
    ],
  },
  {
    key: 'impact',
    label: 'Impact',
    stats: [
      { key: 'xt_total', label: 'Menace créée (xT)', from: 'advanced_possession_value' },
      { key: 'xg_chain', label: 'xG impliqué', from: 'advanced_creation' },
      { key: 'xg_buildup', label: 'xG de construction', from: 'advanced_creation' },
    ],
  },
  {
    key: 'defence',
    label: 'Défense',
    stats: [
      { key: 'matchstats.headers.tackles', label: 'Tacles' },
      { key: 'interceptions', label: 'Interceptions' },
      { key: 'recoveries', label: 'Ballons récupérés' },
      { key: 'clearances', label: 'Dégagements' },
      { key: 'shot_blocks', label: 'Tirs bloqués' },
      { key: 'ground_duels_won', label: 'Duels au sol gagnés' },
      { key: 'aerials_won', label: 'Duels aériens gagnés' },
      { key: 'dribbled_past', label: 'Fois dribblé' },
    ],
  },
  {
    key: 'goalkeeping',
    label: 'Gardien',
    stats: [
      { key: 'goals_conceded', label: 'Buts encaissés' },
      { key: 'goals_prevented', label: 'Buts évités' },
      { key: 'expected_goals_on_target_faced', label: 'xG cadrés subis' },
      { key: 'saves', label: 'Arrêts' },
      { key: 'keeper_high_claim', label: 'Sorties aériennes' },
      {
        key: 'distribution_accuracy',
        label: 'Précision des relances',
        from: 'advanced_goalkeeping',
        unit: 'percent',
      },
    ],
  },
]

const LOWER_IS_BETTER = new Set([
  'ppda',
  'dispossessed',
  'yellow_cards',
  'red_cards',
  'big_chance_missed_title',
  'dribbled_past',
  'goals_conceded',
  'expected_goals_on_target_faced',
])

export function isLowerBetter(key: string) {
  return LOWER_IS_BETTER.has(key)
}

function curate(
  themes: Theme[],
  groups: SeasonStatGroup[],
  defaultUnit?: StatUnit,
): SeasonStatGroup[] {
  return themes
    .map((theme) => ({
      key: theme.key,
      label: theme.label,
      stats: theme.stats.flatMap((definition) => {
        for (const group of groups) {
          const matches = definition.from
            ? group.key === definition.from
            : !group.key.includes('advanced_') && group.key !== 'match_events'
          const stat = matches && group.stats.find((item) => item.key === definition.key)
          if (stat) {
            return [
              {
                ...stat,
                label: definition.label,
                unit: definition.unit ?? stat.unit ?? defaultUnit,
              },
            ]
          }
        }
        return []
      }),
    }))
    .filter((group) => group.stats.length > 0)
}

export function curateTeamStats(groups: SeasonStatGroup[]) {
  return curate(TEAM_THEMES, groups, 'per_90')
}

export function curatePlayerStats(groups: SeasonStatGroup[], isGoalkeeper: boolean) {
  return curate(PLAYER_THEMES, groups).filter(
    (group) => group.key !== 'goalkeeping' || isGoalkeeper,
  )
}

const ESSENTIALS: Record<string, string[]> = {
  Gardien: [
    'goals_conceded',
    'goals_prevented',
    'expected_goals_on_target_faced',
    'saves',
    'keeper_high_claim',
    'distribution_accuracy',
    'pass_accuracy',
    'long_balls_accurate',
    'recoveries',
  ],
  Défenseur: [
    'matchstats.headers.tackles',
    'interceptions',
    'recoveries',
    'clearances',
    'shot_blocks',
    'ground_duels_won',
    'aerials_won',
    'dribbled_past',
    'pass_accuracy',
    'progressive_passes',
    'progressive_carries',
    'accurate_crosses',
    'expected_assists',
  ],
  Milieu: [
    'xg_and_xa',
    'key_passes',
    'sca',
    'pass_accuracy',
    'progressive_passes',
    'passes_into_final_third',
    'progressive_carries',
    'dispossessed',
    'xt_total',
    'xg_buildup',
    'matchstats.headers.tackles',
    'interceptions',
    'recoveries',
    'ground_duels_won',
  ],
  Attaquant: [
    'goals',
    'expected_goals',
    'expected_goals_non_penalty',
    'total_shots',
    'ShotsOnTarget',
    'touches_opp_box',
    'big_chance_missed_title',
    'assists',
    'expected_assists',
    'key_passes',
    'sca',
    'take_ons_won',
    'progressive_carries',
    'xt_total',
  ],
}

/** Stats les plus utiles au poste ; toutes si le poste est inconnu. */
export function essentialStats(groups: SeasonStatGroup[], category: string | null) {
  const keys = category ? ESSENTIALS[category] : undefined
  if (!keys) return groups
  return groups
    .map((group) => ({
      ...group,
      stats: group.stats.filter((stat) => keys.includes(stat.key)),
    }))
    .filter((group) => group.stats.length > 0)
}

/**
 * Efficacité devant le but : écart entre les buts marqués et les xG (qualité des occasions).
 * Positif pour « Buts − xG » : il marque plus que ses occasions ne le laissent prévoir
 * (surperformance). Positif pour « xG − buts » : il marque moins (sous-performance).
 */
export const PERFORMANCE_GROUP = { key: 'performance', label: 'Efficacité (buts vs xG)' }
export const GOALS_MINUS_XG = 'goals_minus_xg'
export const XG_MINUS_GOALS = 'xg_minus_goals'

function delta(a: number | null | undefined, b: number | null | undefined) {
  return a === null || a === undefined || b === null || b === undefined
    ? null
    : Math.round((a - b) * 100) / 100
}

/** Ajoute le groupe « Efficacité » aux stats d'un joueur qui a des xG. */
export function withFinishingDelta(groups: SeasonStatGroup[]): SeasonStatGroup[] {
  const finishing = groups.find((group) => group.key === 'finishing')
  const goals = finishing?.stats.find((stat) => stat.key === 'goals')
  const xg = finishing?.stats.find((stat) => stat.key === 'expected_goals')
  if (!goals || !xg) return groups
  const stat = (key: string, label: string, sign: 1 | -1): SeasonStat => ({
    ...goals,
    key,
    label,
    unit: 'per_90',
    value:
      delta(sign > 0 ? goals.value : xg.value, sign > 0 ? xg.value : goals.value) ?? 0,
    total: null,
    percentage: null,
    season_total: delta(
      sign > 0 ? goals.season_total : xg.season_total,
      sign > 0 ? xg.season_total : goals.season_total,
    ),
  })
  const performance: SeasonStatGroup = {
    ...PERFORMANCE_GROUP,
    stats: [
      stat(GOALS_MINUS_XG, 'Buts − xG (surperformance)', 1),
      stat(XG_MINUS_GOALS, 'xG − buts (sous-performance)', -1),
    ],
  }
  const at = groups.indexOf(finishing!) + 1
  return [...groups.slice(0, at), performance, ...groups.slice(at)]
}

const PLAYER_STAT_ORDER = PLAYER_THEMES.flatMap((theme) => [
  ...theme.stats.map((stat) => `stat:${theme.key}:${stat.key}`),
  ...(theme.key === 'finishing'
    ? [GOALS_MINUS_XG, XG_MINUS_GOALS].map(
        (key) => `stat:${PERFORMANCE_GROUP.key}:${key}`,
      )
    : []),
])

/** Rang d'une clé de classement dans l'ordre du catalogue. */
export function playerStatOrder(featureKey: string) {
  return PLAYER_STAT_ORDER.indexOf(featureKey)
}

/** Clés demandées à l'API pour le classement. */
export const PLAYER_STAT_KEYS = [
  ...new Set(PLAYER_THEMES.flatMap((theme) => theme.stats.map((stat) => stat.key))),
]

export type PizzaStat = { key: string; label: string }

/** Stats du profil « pizza », par poste. */
export const PLAYER_PIZZA: Record<string, PizzaStat[]> = {
  Gardien: [
    { key: 'goals_prevented', label: 'Buts évités' },
    { key: 'saves', label: 'Arrêts' },
    { key: 'goals_conceded', label: 'Buts encaissés' },
    { key: 'keeper_high_claim', label: 'Sorties aériennes' },
    { key: 'distribution_accuracy', label: 'Précision relances' },
    { key: 'pass_accuracy', label: 'Précision passes' },
    { key: 'long_balls_accurate', label: 'Longs ballons réussis' },
    { key: 'progressive_passes', label: 'Passes progressives' },
    { key: 'recoveries', label: 'Ballons récupérés' },
  ],
  Défenseur: [
    { key: 'matchstats.headers.tackles', label: 'Tacles' },
    { key: 'interceptions', label: 'Interceptions' },
    { key: 'recoveries', label: 'Ballons récupérés' },
    { key: 'clearances', label: 'Dégagements' },
    { key: 'shot_blocks', label: 'Tirs bloqués' },
    { key: 'ground_duels_won', label: 'Duels au sol gagnés' },
    { key: 'aerials_won', label: 'Duels aériens gagnés' },
    { key: 'dribbled_past', label: 'Fois dribblé' },
    { key: 'pass_accuracy', label: 'Précision passes' },
    { key: 'progressive_passes', label: 'Passes progressives' },
    { key: 'progressive_carries', label: 'Courses progressives' },
    { key: 'expected_assists', label: 'xA' },
  ],
  Milieu: [
    { key: 'xg_and_xa', label: 'xG + xA' },
    { key: 'key_passes', label: 'Passes clés' },
    { key: 'sca', label: 'Actions menant à un tir' },
    { key: 'pass_accuracy', label: 'Précision passes' },
    { key: 'progressive_passes', label: 'Passes progressives' },
    { key: 'passes_into_final_third', label: 'Passes dernier tiers' },
    { key: 'progressive_carries', label: 'Courses progressives' },
    { key: 'take_ons_won', label: 'Dribbles réussis' },
    { key: 'xt_total', label: 'Menace créée (xT)' },
    { key: 'matchstats.headers.tackles', label: 'Tacles' },
    { key: 'interceptions', label: 'Interceptions' },
    { key: 'recoveries', label: 'Ballons récupérés' },
  ],
  Attaquant: [
    { key: 'goals', label: 'Buts' },
    { key: 'expected_goals_non_penalty', label: 'xG hors penalty' },
    { key: 'total_shots', label: 'Tirs' },
    { key: 'ShotsOnTarget', label: 'Tirs cadrés' },
    { key: 'touches_opp_box', label: 'Touches dans la surface' },
    { key: 'expected_assists', label: 'xA' },
    { key: 'key_passes', label: 'Passes clés' },
    { key: 'sca', label: 'Actions menant à un tir' },
    { key: 'take_ons_won', label: 'Dribbles réussis' },
    { key: 'progressive_carries', label: 'Courses progressives' },
    { key: 'xt_total', label: 'Menace créée (xT)' },
    { key: 'aerials_won', label: 'Duels aériens gagnés' },
  ],
}

export const TEAM_PIZZA: PizzaStat[] = [
  { key: 'summary:points', label: 'Points par match' },
  { key: 'summary:goals_for', label: 'Buts marqués' },
  { key: 'summary:goals_against', label: 'Buts encaissés' },
  { key: 'stat:attack:expected_goals', label: 'xG' },
  { key: 'stat:attack:total_shots', label: 'Tirs' },
  { key: 'stat:attack:touches_opp_box', label: 'Touches dans la surface' },
  { key: 'stat:creation:key_passes', label: 'Passes clés' },
  { key: 'stat:possession:possession_pct', label: 'Possession' },
  { key: 'stat:possession:pass_accuracy', label: 'Précision passes' },
  { key: 'stat:possession:progressive_passes', label: 'Passes progressives' },
  { key: 'stat:territory:field_tilt', label: 'Domination territoriale' },
  { key: 'stat:defence:ppda', label: 'PPDA' },
  { key: 'stat:defence:high_turnovers', label: 'Récupérations hautes' },
  { key: 'stat:defence:interceptions', label: 'Interceptions' },
]
