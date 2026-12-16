export type Range = { min: number | null; max: number | null }

export const NO_LIMIT: Range = { min: null, max: null }

export function isLimited(range: Range) {
  return range.min !== null || range.max !== null
}

/** Une valeur inconnue n'est écartée que si le filtre est actif. */
export function inRange(value: number | null, range: Range) {
  if (!isLimited(range)) return true
  return (
    value !== null &&
    (range.min === null || value >= range.min) &&
    (range.max === null || value <= range.max)
  )
}
