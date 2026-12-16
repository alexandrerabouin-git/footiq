import { featureLabel, type ValueMode } from '../format'
import type { TeamRankingFeature } from '../types'

/** Liste des stats, regroupées par thème. */
export function FeatureSelect({
  label,
  features,
  value,
  mode,
  onChange,
}: {
  label: string
  features: TeamRankingFeature[]
  value: string
  mode: ValueMode
  onChange: (key: string) => void
}) {
  const categories = [...new Set(features.map((feature) => feature.category))]
  return (
    <label className="club-ranking-control">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {categories.map((category) => (
          <optgroup key={category} label={category}>
            {features
              .filter((feature) => feature.category === category)
              .map((feature) => (
                <option key={feature.key} value={feature.key}>
                  {featureLabel(feature, mode)}
                </option>
              ))}
          </optgroup>
        ))}
      </select>
    </label>
  )
}
