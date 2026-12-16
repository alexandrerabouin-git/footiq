import type { Range } from '../range'

export function RangeFilter({
  label,
  range,
  onChange,
  step,
}: {
  label: string
  range: Range
  onChange: (range: Range) => void
  step: number
}) {
  const invalid = range.min !== null && range.max !== null && range.min > range.max

  function field(bound: keyof Range, placeholder: string) {
    return (
      <input
        type="number"
        min={0}
        step={step}
        inputMode="decimal"
        placeholder={placeholder}
        aria-label={`${label}, ${placeholder.toLowerCase()}`}
        aria-invalid={invalid}
        value={range[bound] ?? ''}
        onChange={(event) => {
          const value = event.target.valueAsNumber
          onChange({ ...range, [bound]: Number.isFinite(value) ? value : null })
        }}
      />
    )
  }

  return (
    <div className="club-ranking-control range-filter" role="group" aria-label={label}>
      <span>{invalid ? `${label} : le minimum dépasse le maximum` : label}</span>
      <div>
        {field('min', 'Min')}
        {field('max', 'Max')}
      </div>
    </div>
  )
}
