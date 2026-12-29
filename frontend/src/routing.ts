import type { AppSection, SectionView } from './sections'
import { TIERS, type Tier } from './tiers'

/**
 * Adresse de chaque page, pour que Retour, l'actualisation et le partage d'un lien marchent.
 *   /                                   accueil
 *   /joueurs/portrait/<id>?niveau=d2    portrait d'un joueur (niveau omis pour le top 5)
 *   /joueurs/comparer · /joueurs/classement · /joueurs/graphiques
 *   /clubs/…                            mêmes vues pour les clubs
 *   /matchs · /matchs/<id>?joueur=<id> liste des matchs, fiche d'un match (joueur ouvert)
 *   /scouting · /assistant
 */
export type Route = {
  section: AppSection
  view: SectionView
  id?: string
  tier: Tier
  /** Adresse qui ne correspond à aucune page. */
  notFound?: boolean
  /** Page des mentions légales et des sources. */
  legal?: boolean
  /** Page de la liste de suivi. */
  watchlist?: boolean
  /** Vue Comparer : joueurs ou clubs comparés (le premier est la référence). */
  compare?: string[]
  /** Fiche d'un match : joueur dont le détail est ouvert. */
  player?: string
}

export const LEGAL_PATH = '/mentions-legales'
export const WATCHLIST_PATH = '/suivi'

const SECTION_SLUGS: Record<AppSection, string> = {
  home: '',
  'player-stats': 'joueurs',
  'club-stats': 'clubs',
  matches: 'matchs',
  scouting: 'scouting',
  assistant: 'assistant',
}

const VIEW_SLUGS: Record<SectionView, string> = {
  portrait: 'portrait',
  profile: 'comparer',
  ranking: 'classement',
  chart: 'graphiques',
}

const sectionOfSlug = (slug: string) =>
  (Object.keys(SECTION_SLUGS) as AppSection[]).find((key) => SECTION_SLUGS[key] === slug)

const viewOfSlug = (slug: string) =>
  (Object.keys(VIEW_SLUGS) as SectionView[]).find((key) => VIEW_SLUGS[key] === slug)

export const hasViews = (section: AppSection) =>
  section === 'player-stats' || section === 'club-stats'

export function parseRoute(location: { pathname: string; search: string }): Route {
  if (location.pathname.replace(/\/$/, '') === LEGAL_PATH)
    return { section: 'home', view: 'portrait', tier: 'top5', legal: true }
  if (location.pathname.replace(/\/$/, '') === WATCHLIST_PATH)
    return { section: 'home', view: 'portrait', tier: 'top5', watchlist: true }
  const [sectionSlug = '', viewSlug = '', rawId] = location.pathname
    .split('/')
    .filter(Boolean)
    .map((part) => decodeURIComponent(part))
  const known = sectionOfSlug(sectionSlug)
  const section = known ?? 'home'
  const view = (hasViews(section) && viewOfSlug(viewSlug)) || 'portrait'
  const niveau = new URLSearchParams(location.search).get('niveau')
  const tier = TIERS.find((item) => item.key === niveau)?.key ?? 'top5'
  const params = new URLSearchParams(location.search)
  if (section === 'matches') {
    const player = (viewSlug && params.get('joueur')) || undefined
    return { section, view: 'portrait', tier, id: viewSlug || undefined, player }
  }
  const id = hasViews(section) && view === 'portrait' && rawId ? rawId : undefined
  const notFound =
    known === undefined || (hasViews(section) && !!viewSlug && !viewOfSlug(viewSlug))
  const ids = new URLSearchParams(location.search).get('ids')
  const compare =
    hasViews(section) && view === 'profile' && ids
      ? ids.split(',').filter(Boolean).slice(0, 5)
      : undefined
  return { section, view, id, tier, notFound, compare }
}

export function routeUrl(route: Route): string {
  const parts = [SECTION_SLUGS[route.section]]
  if (hasViews(route.section)) {
    parts.push(VIEW_SLUGS[route.view])
    if (route.view === 'portrait' && route.id) parts.push(encodeURIComponent(route.id))
  }
  if (route.section === 'matches' && route.id) {
    // fiche d'un match : valable quel que soit le niveau choisi
    const query = route.player ? `?joueur=${encodeURIComponent(route.player)}` : ''
    return `/matchs/${encodeURIComponent(route.id)}${query}`
  }
  const path = '/' + parts.filter(Boolean).join('/')
  // Le niveau ne concerne que l'accueil, les joueurs et les clubs.
  const tiered = route.section !== 'scouting' && route.section !== 'assistant'
  const query = new URLSearchParams()
  if (route.tier !== 'top5' && tiered) query.set('niveau', route.tier)
  // Comparaison partageable : la sélection est inscrite dans l'adresse
  if (hasViews(route.section) && route.view === 'profile' && route.compare?.length)
    query.set('ids', route.compare.join(','))
  const search = query.toString().replace(/%2C/g, ',')
  return search ? `${path}?${search}` : path
}

/** Change de page depuis un lien interne, sans recharger : l'application relit l'adresse. */
export function navigate(url: string) {
  window.history.pushState(null, '', url)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

/** Lien interne : clic simple géré par l'application, Ctrl/Cmd+clic ouvre un onglet. */
export function onInternalLink(
  event: {
    preventDefault(): void
    button: number
    ctrlKey: boolean
    metaKey: boolean
    shiftKey: boolean
    altKey: boolean
  },
  url: string,
) {
  if (
    event.button !== 0 ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey
  )
    return
  event.preventDefault()
  navigate(url)
}

export const matchUrl = (id: string, player?: string) =>
  `/matchs/${encodeURIComponent(id)}${player ? `?joueur=${encodeURIComponent(player)}` : ''}`
