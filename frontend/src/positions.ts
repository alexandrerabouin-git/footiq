import type { Player, PositionCategory } from './types'

type PositionGroup = {
  category: PositionCategory | null
  label: string
  /** Postes précis, dans l'ordre d'affichage. */
  roles: string[]
}

export const POSITION_GROUPS: PositionGroup[] = [
  { category: 'Gardien', label: 'Gardiens', roles: [] },
  {
    category: 'Défenseur',
    label: 'Défenseurs',
    roles: [
      'Piston droit',
      'Piston gauche',
      'Latéral droit',
      'Latéral gauche',
      'Défenseur central',
    ],
  },
  {
    category: 'Milieu',
    label: 'Milieux',
    roles: ['Milieu central', 'Milieu droit', 'Milieu gauche', 'Milieu offensif'],
  },
  {
    category: 'Attaquant',
    label: 'Attaquants',
    roles: ['Ailier droit', 'Ailier gauche', 'Avant-centre'],
  },
  { category: null, label: 'Poste non renseigné', roles: [] },
]

const ROLE_ORDER = new Map(
  POSITION_GROUPS.flatMap((group) => group.roles).map((role, index) => [role, index]),
)

export function comparePositions(a: Player, b: Player) {
  const groupOf = (player: Player) =>
    POSITION_GROUPS.findIndex((group) => group.category === player.position_category)
  const orderOf = (player: Player) => ROLE_ORDER.get(player.position_label ?? '') ?? 99
  return groupOf(a) - groupOf(b) || orderOf(a) - orderOf(b)
}

/** Poste principal, suivi du poste secondaire s'il y en a un. */
export function positionText(player: Player | undefined) {
  const main = player?.position_label ?? player?.position_category ?? 'Poste non renseigné'
  return player?.secondary_label ? `${main}, ${player.secondary_label.toLowerCase()}` : main
}

/** Correspond à une grande catégorie ou à un poste, principal ou secondaire. */
export function playsAt(player: Player | undefined, selection: string[]) {
  if (selection.length === 0) return true
  if (!player) return false
  return [
    player.position_category,
    player.position_label,
    player.secondary_category,
    player.secondary_label,
  ].some((position) => position !== null && selection.includes(position))
}
