import type { SeasonStatGroup, StatUnit } from './stats'
import type { Tier } from './tiers'

export type PlayerProfile = {
  date_of_birth: string | null
  height_cm: number | null
  preferred_foot: 'left' | 'right' | 'both' | null
  nationality: string | null
  national_team: string | null
  shirt_number: number | null
  club_bsd_id: number | null
  club_name: string | null
  contract_until: string | null
  market_value_eur: number | null
  updated_at: string
}

export type Team = {
  id: string
  name: string
  image_url: string | null
}

export type PositionCategory = 'Gardien' | 'Défenseur' | 'Milieu' | 'Attaquant'

export type Player = {
  id: string
  name: string
  position_id: number | null
  position_label: string | null
  position_category: PositionCategory | null
  secondary_label: string | null
  secondary_category: PositionCategory | null
  image_url: string | null
  team_id: string | null
  current_team_id: string | null
  last_appearance_date: string | null
  minutes_played: number
  playing_time_pct: number | null
  team_ids: string[]
  profile: PlayerProfile | null
}

export type PlayerHeatmap = {
  length: number
  width: number
  frame: string
  actions: number
  matches: number
  cells: { x: number; y: number; actions: number }[]
}

export type PlayerSeasonStats = {
  player_id: string
  player_name: string
  season: string
  matches_played: number
  starts: number
  minutes_played: number
  goals: number
  assists: number
  goals_total: number
  assists_total: number
  average_rating: number | null
  groups: SeasonStatGroup[]
  heatmap: PlayerHeatmap | null
}

export type TeamSeasonStats = {
  team_id: string
  team_name: string
  image_url: string | null
  league_key: string
  season: string
  matches_played: number
  matches_with_scores: number
  wins: number
  draws: number
  losses: number
  points: number
  goals_for: number
  goals_against: number
  groups: SeasonStatGroup[]
}

export type ClubRankingResponse = {
  season: string
  teams: TeamSeasonStats[]
}

export type PlayerRankingRow = {
  player_id: string
  player_name: string
  image_url: string | null
  league_key: string | null
  current_league_key: string | null
  team_id: string | null
  team_name: string | null
  team_image_url: string | null
  matches_played: number
  minutes_played: number
  playing_time_pct: number | null
  groups: SeasonStatGroup[]
}

export type PlayerRankingResponse = {
  season: string
  player_count: number
  players: PlayerRankingRow[]
}

export type TeamRankingFeature = {
  key: string
  label: string
  category: string
  lowerIsBetter?: boolean
  unit?: StatUnit
}

export type League = {
  id: string
  key: string
  name: string
  country_code: string
  team_count: number
  player_count: number
  teams: Team[]
  players: Player[]
}

export type PlayerCollection = {
  season: string
  league_count: number
  team_count: number
  player_count: number
  leagues: League[]
}

export type PortraitStat = {
  key: string
  label: string
  unit: StatUnit | null
  value: number | null
  season_total?: number | null
  per_match?: number | null
  percentile: number | null
  lower_is_better: boolean
  meaning?: string | null
  adjusted?: number | null
  weight?: number
  share?: number
}

export type PortraitTheme = {
  key: string
  label: string
  percentile: number | null
  level: string | null
  stats: PortraitStat[]
}

type PortraitBase = {
  id: string
  tier: Tier
  tier_label: string
  tier_of: string
  name: string
  image_url: string | null
  league: string | null
  level: { percentile: number | null; label: string | null } | null
  cohort_size: number
  archetypes: { name: string; why: string; score?: number }[]
  summary: string[]
  play: { title: string; kind: 'text' | 'list'; lines: string[] }[]
  themes: PortraitTheme[]
  strengths: PortraitStat[]
  weaknesses: PortraitStat[]
  heatmap: PlayerHeatmap | null
}

export type PlayerPortrait = PortraitBase & {
  kind: 'player'
  team: string | null
  team_id: string | null
  team_image_url: string | null
  position: PositionCategory | null
  position_detail: string | null
  secondary_detail: string | null
  age: number | null
  nationality: string | null
  foot: 'left' | 'right' | 'both' | null
  height_cm: number | null
  market_value_eur: number | null
  contract_until: string | null
  minutes: number
  matches: number
  starts: number | null
  playing_time_pct: number
  in_cohort: boolean
  cohort_label: string
  /** Indice de niveau : moyenne pondérée des centiles sur les stats clés du poste, sur 100. */
  index: number | null
  /** Évolution de l'indice depuis la mise à jour précédente (date `index_since`). */
  index_change: number | null
  index_since: string | null
  goals: number | null
  assists: number | null
  average_rating: number | null
  key_stats: PortraitStat[]
  highlights: {
    goals?: { per_90: number | null; team_rank: number | null; top5_rank: number | null }
    assists?: {
      per_90: number | null
      team_rank: number | null
      top5_rank: number | null
    }
    goal_share?: number
    rating?: { group_rank: number | null; group_size: number }
    value?: { top5_rank: number | null; group_rank: number | null }
    contract_months: number | null
    team_matches: number | null
  }
  context: { team_possession: number | null; adjusted: boolean }
  usage: string
  role: {
    name: string
    why: string
    score: number
    size: number
    traits: string[]
  } | null
  similar: {
    id: string
    name: string
    team: string | null
    league: string | null
    image_url: string | null
    position_detail: string | null
    age: number | null
    score: number
    role: string | null
    reasons: string[]
    tier: Tier
  }[]
  similar_by_tier: Partial<Record<Tier, PlayerPortrait['similar']>>
}

export type ClubPortrait = PortraitBase & {
  kind: 'club'
  rank: number
  league_size: number
  matches: number
  points: number
  wins: number
  draws: number
  losses: number
  goals_for: number
  goals_against: number
  highlights: {
    points_per_match: number | null
    goal_difference: number
    goals_for_per_match: number | null
    goals_against_per_match: number | null
    attack_league_rank: number | null
    attack_top5_rank: number | null
    defence_league_rank: number | null
    defence_top5_rank: number | null
  }
  style: {
    label: string
    low: string
    high: string
    key: string
    percentile: number
    value: number | null
    unit: StatUnit | null
    text: string | null
  }[]
  key_players: {
    id: string
    name: string
    image_url: string | null
    position: PositionCategory | null
    position_detail: string | null
    age: number | null
    role: string | null
    playing_time_pct: number
  }[]
  leaders: {
    label: string
    id: string
    name: string
    image_url: string | null
    value: number
    unit?: string
  }[]
  similar: {
    id: string
    name: string
    league: string | null
    image_url: string | null
    score: number
  }[]
}

/** Carte compacte d'un joueur (liste de suivi). */
export type PlayerCard = {
  id: string
  name: string
  image_url: string | null
  team: string | null
  team_id: string | null
  team_image_url: string | null
  league: string | null
  tier: Tier
  position_detail: string | null
  age: number | null
  market_value_eur: number | null
  contract_until: string | null
  playing_time_pct: number
  minutes: number
  role: string | null
  index: number | null
  top: { key: string; label: string; percentile: number }[]
}

export type KeyStatsTable = {
  groups: Record<
    string,
    {
      plural: string
      size: number
      stats: {
        key: string
        label: string
        weight: number
        share: number
        unit: StatUnit | null
        lower_is_better: boolean
        adjusted: boolean
      }[]
    }
  >
  /** Par joueur : groupe de poste, note globale et [valeur, centile] de chaque stat clé. */
  players: Record<
    string,
    {
      group: string
      /** Indice de niveau, sur 100. */
      index: number | null
      stats: Record<string, [number | null, number | null]>
    }
  >
}

/* Scouting */
export type ScoutIndexPlayer = {
  id: string
  name: string
  team: string | null
  tier: Tier
  group: string
  position_detail: string | null
  image_url: string | null
  in_cohort: boolean
}

export type ScoutOptions = {
  groups: {
    key: string
    label: string
    roles: { name: string; why: string }[]
    qualities: { key: string; label: string; kind: 'stat' | 'style' }[]
  }[]
  tiers: {
    key: Tier
    label: string
    short: string
    leagues: { key: string; name: string }[]
  }[]
  nationalities: string[]
  max_age: number
}

export type ScoutResult = {
  id: string
  name: string
  team: string | null
  team_id: string | null
  league: string | null
  tier: Tier
  position_detail: string | null
  group: string | null
  age: number | null
  image_url: string | null
  market_value_eur: number | null
  contract_until: string | null
  foot: string | null
  nationality: string | null
  height_cm: number | null
  minutes: number
  matches: number
  playing_time_pct: number
  index: number | null
  role: string | null
  role_score: number | null
  second_role: string | null
  match: number | null
  similarity: number | null
  similarity_parts: Partial<Record<'roles' | 'zones', number>>
  fit: number | null
  searched_role_score: number | null
  qualities: { key: string; label: string; pct: number }[]
}

export type ScoutResponse = {
  reference: (ScoutIndexPlayer & { role: string | null; league: string | null }) | null
  group: string | null
  role: string | null
  qualities: { key: string; label: string; min: number }[]
  total: number
  results: ScoutResult[]
}
