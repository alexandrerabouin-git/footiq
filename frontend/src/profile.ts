import type { PlayerProfile } from './types'

const COUNTRIES: Record<string, string> = {
  England: 'Angleterre',
  'Cape Verde': 'Cap-Vert',
  Scotland: 'Écosse',
  Wales: 'Pays de Galles',
  'Northern Ireland': 'Irlande du Nord',
  USA: 'États-Unis',
  'DR Congo': 'RD Congo',
  'Congo Republic': 'Congo',
}

let frenchByEnglish: Map<string, string> | undefined

/** Le fournisseur donne les pays en anglais ; le navigateur sait les traduire. */
export function countryName(english: string) {
  if (COUNTRIES[english]) return COUNTRIES[english]
  if (!frenchByEnglish) {
    frenchByEnglish = new Map()
    const en = new Intl.DisplayNames('en', { type: 'region' })
    const fr = new Intl.DisplayNames('fr', { type: 'region' })
    for (let first = 65; first <= 90; first += 1) {
      for (let second = 65; second <= 90; second += 1) {
        const code = String.fromCharCode(first, second)
        const name = en.of(code)?.replaceAll('’', "'")
        if (name && name !== code && !frenchByEnglish.has(name)) {
          frenchByEnglish.set(name, fr.of(code) ?? name)
        }
      }
    }
  }
  return frenchByEnglish.get(english.replaceAll('’', "'")) ?? english
}

export function formatDate(iso: string) {
  const [year, month, day] = iso.slice(0, 10).split('-')
  return `${day}/${month}/${year}`
}

export function age(birth: string) {
  const [year, month, day] = birth.split('-').map(Number)
  const now = new Date()
  const passed =
    now.getMonth() + 1 > month || (now.getMonth() + 1 === month && now.getDate() >= day)
  return now.getFullYear() - year - (passed ? 0 : 1)
}

export function formatEuros(value: number) {
  if (value >= 1_000_000_000)
    return `${(value / 1_000_000_000).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} Md€`
  return value >= 1_000_000
    ? `${(value / 1_000_000).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} M€`
    : `${Math.round(value / 1000).toLocaleString('fr-FR')} k€`
}

const FEET = { left: 'Gauche', right: 'Droit', both: 'Les deux' }

export function profileRows(profile: PlayerProfile): [string, string][] {
  const { date_of_birth, height_cm, shirt_number, market_value_eur } = profile
  // Un contrat dépassé signale une donnée ancienne : mieux vaut ne rien afficher.
  const contract =
    profile.contract_until && new Date(profile.contract_until) >= new Date()
      ? formatDate(profile.contract_until)
      : null
  const rows: [string, string | null][] = [
    ['Nationalité', profile.nationality && countryName(profile.nationality)],
    [
      'Naissance',
      date_of_birth && `${formatDate(date_of_birth)} (${age(date_of_birth)} ans)`,
    ],
    ['Taille', height_cm === null ? null : `${height_cm} cm`],
    ['Pied fort', profile.preferred_foot && FEET[profile.preferred_foot]],
    ['Numéro', shirt_number === null ? null : String(shirt_number)],
    ['Club actuel', profile.club_name],
    ['Fin de contrat', contract],
    [
      'Valeur marchande',
      market_value_eur === null ? null : formatEuros(market_value_eur),
    ],
  ]
  return rows.filter((row): row is [string, string] => Boolean(row[1]))
}
