import type { ReactNode } from 'react'
import { formatNumber, type ValueMode } from '../format'
import type { SeasonStat, SeasonStatGroup } from '../stats'

/** Tuile de résumé : total de la saison, et moyenne par 90 min si elle a un sens. */
export function StatTile({
  label,
  value,
  per90,
}: {
  label: string
  value: ReactNode
  per90?: string
}) {
  return (
    <div className="stat-tile">
      <strong>{value}</strong>
      <span className="stat-name">{label}</span>
      {per90 !== undefined && <small>{per90} / 90 min</small>}
    </div>
  )
}

function seasonValue(stat: SeasonStat) {
  if (stat.unit === 'percent') return `${formatNumber(stat.value, 1)} %`
  if (stat.unit !== 'per_90')
    return formatNumber(stat.value, stat.unit === 'total' ? 0 : 2)
  if (stat.season_total === null) return '—'
  return formatNumber(stat.season_total, 2)
}

export function StatTable({ group }: { group: SeasonStatGroup }) {
  return (
    <table className="stat-table">
      <thead>
        <tr>
          <th scope="col">{group.label}</th>
          <th scope="col">Saison</th>
          <th scope="col">/ 90 min</th>
        </tr>
      </thead>
      <tbody>
        {group.stats.map((stat) => (
          <tr key={stat.key}>
            <th scope="row">
              <span className="stat-name">{stat.label}</span>
              {stat.unit !== 'percent' && stat.percentage !== null && (
                <small>{formatNumber(stat.percentage, 1)} % de réussite</small>
              )}
            </th>
            <td>{seasonValue(stat)}</td>
            <td>{stat.unit === 'per_90' ? formatNumber(stat.value, 2) : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function ModeSwitch({
  mode,
  onChange,
  perLabel = 'Par 90 min',
}: {
  mode: ValueMode
  onChange: (mode: ValueMode) => void
  /** « Par match » pour les clubs. */
  perLabel?: string
}) {
  return (
    <div className="mode-switch" role="group" aria-label="Type de valeur">
      <button
        type="button"
        aria-pressed={mode === 'per_90'}
        onClick={() => onChange('per_90')}
      >
        {perLabel}
      </button>
      <button
        type="button"
        aria-pressed={mode === 'season'}
        onClick={() => onChange('season')}
      >
        Total saison
      </button>
    </div>
  )
}
