import type { SeasonStat, StatUnit } from './stats'
import type { TeamRankingFeature } from './types'
import { formatEuros } from './profile'

export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()
}

/** Nombre au format français, avec un nombre de décimales fixe pour aligner les colonnes. */
export function formatNumber(value: number, fractionDigits = 0) {
  return value.toLocaleString('fr-FR', {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  })
}

/** Graduation d'axe : retire les zéros inutiles (« 1,00 » → « 1 », « 0,50 » → « 0,5 »). */
export function trimZeros(label: string) {
  return label.replace(/(,\d*?)0+(?!\d)/, '$1').replace(/,(?!\d)/, '')
}

export type ValueMode = 'per_90' | 'season'

/** `per` : unité des valeurs ramenées (« par 90 min » pour les joueurs, « par match » pour les clubs). */
function unitSuffix(unit: StatUnit | undefined, mode: ValueMode, per: string) {
  if (unit === 'percent') return ' (%)'
  if (unit === 'average') return ' (moyenne)'
  if (unit === 'total' || unit === 'money') return ''
  return mode === 'season' ? ', total saison' : ` ${per}`
}

export function featureLabel(
  feature: TeamRankingFeature,
  mode: ValueMode,
  per = 'par 90 min',
) {
  return `${feature.label}${unitSuffix(feature.unit, mode, per)}`
}

/** Valeur classée d'une stat : cumul pour un volume en mode saison. */
export function rankedStatValue(stat: SeasonStat | undefined, mode: ValueMode) {
  if (!stat) return null
  return mode === 'season' && stat.unit === 'per_90' ? stat.season_total : stat.value
}

export function formatTeamPer90(value: number, matches: number) {
  return matches > 0 ? formatNumber(value / matches, 2) : '—'
}

export function formatRankingValue(value: number, feature: TeamRankingFeature) {
  if (feature.unit === 'money') return formatEuros(value)
  const formatted = formatNumber(value, feature.unit === 'percent' ? 1 : 2)
  return feature.unit === 'percent' ? `${formatted} %` : formatted
}

/** Couleur d'une part selon le centile, du rouge (faible) au vert (élite). */
export function percentileColor(value: number) {
  if (value >= 80) return '#1fd38f'
  if (value >= 60) return '#55c76a'
  if (value >= 40) return '#b5b820'
  if (value >= 20) return '#e8890c'
  return '#e2574c'
}
