/** Niveaux de compétition : chaque joueur et chaque club est comparé à son niveau. */
export type Tier = 'top5' | 'tremplin' | 'd2'

export const TIERS: {
  key: Tier
  label: string
  short: string
  of: string
  leagues: string
}[] = [
  {
    key: 'top5',
    label: 'Top 5 européen',
    short: 'Top 5',
    of: 'du top 5',
    leagues: 'Premier League, LaLiga, Serie A, Bundesliga, Ligue 1',
  },
  {
    key: 'tremplin',
    label: 'Tremplins européens',
    short: 'Tremplins',
    of: 'des ligues tremplins',
    leagues: 'Pays-Bas, Portugal, Belgique, Turquie, Écosse, Autriche, Suisse, Danemark',
  },
  {
    key: 'd2',
    label: 'Deuxièmes divisions',
    short: 'D2',
    of: 'des deuxièmes divisions',
    leagues: 'Championship, Ligue 2, 2. Bundesliga, Serie B, LaLiga2',
  },
]

export const tierOf = (tier: Tier) => TIERS.find((item) => item.key === tier) ?? TIERS[0]
