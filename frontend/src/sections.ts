import type { IconName } from './components/ui'

export type AppSection =
  'home' | 'player-stats' | 'club-stats' | 'matches' | 'scouting' | 'assistant'

export type SectionView = 'portrait' | 'profile' | 'ranking' | 'chart'

export const VIEW_ORDER: SectionView[] = ['portrait', 'profile', 'ranking', 'chart']

/** Vues regroupées sous un même onglet. */
export const VIEWS: Partial<
  Record<AppSection, Record<SectionView, { label: string; copy: string }>>
> = {
  'club-stats': {
    portrait: {
      label: 'Portrait',
      copy: 'Qui est ce club : résultats, identité de jeu, forces, faiblesses et zones occupées.',
    },
    profile: {
      label: 'Comparer',
      copy: 'Compare des clubs en centiles, face aux clubs du même niveau.',
    },
    ranking: {
      label: 'Classement',
      copy: 'Les meilleurs clubs sur la statistique de ton choix.',
    },
    chart: {
      label: 'Graphiques',
      copy: 'Croise deux statistiques pour situer chaque club.',
    },
  },
  'player-stats': {
    portrait: {
      label: 'Portrait',
      copy: 'Qui est ce joueur : rôle, style de jeu, niveau par domaine, forces, faiblesses et zones occupées.',
    },
    profile: {
      label: 'Comparer',
      copy: 'Compare des joueurs en centiles, face aux joueurs du même poste et du même niveau.',
    },
    ranking: {
      label: 'Classement',
      copy: 'Les meilleurs joueurs sur la statistique de ton choix.',
    },
    chart: {
      label: 'Graphiques',
      copy: 'Croise deux statistiques pour repérer les profils qui sortent du lot.',
    },
  },
}

export const SECTIONS: {
  key: AppSection
  label: string
  icon: IconName
  title: string
  copy: string
}[] = [
  {
    key: 'home',
    label: 'Accueil',
    icon: 'home',
    title: 'Accueil',
    copy: '',
  },
  {
    key: 'player-stats',
    label: 'Joueurs',
    icon: 'player',
    title: 'Joueurs',
    copy: '',
  },
  {
    key: 'club-stats',
    label: 'Clubs',
    icon: 'shield',
    title: 'Clubs',
    copy: '',
  },
  {
    key: 'matches',
    label: 'Matchs',
    icon: 'match',
    title: 'Matchs',
    copy: 'Le récap de chaque match : buts, compositions, stats des deux équipes et note FootIQ de chaque joueur.',
  },
  {
    key: 'scouting',
    label: 'Scouting',
    icon: 'scout',
    title: 'Scouting',
    copy: 'Trouve des joueurs qui jouent comme un autre, ou qui ont le profil que tu cherches.',
  },
  {
    key: 'assistant',
    label: 'Assistant',
    icon: 'chat',
    title: 'Assistant',
    copy: 'Pose tes questions de scouting en français : l’assistant cherche dans les données FootIQ et justifie ses choix.',
  },
]
