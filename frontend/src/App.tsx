import {
  Activity,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'
import { prefetch, SEASON, urls, useApi } from './api'
import type { OpenPortrait } from './components/Portrait'
import { BackToTop, NotFound, PageSkeleton, SiteFooter } from './components/Chrome'
import { ErrorBoundary } from './components/ErrorBoundary'
import { EntityPicker } from './components/ProfileExplorer'
import { BrandMark, Icon } from './components/ui'
import { useDirectory, useRecents } from './directory'
import { ClubRankingPage } from './pages/ClubRankingPage'
import { HomePage } from './pages/HomePage'
import { PlayerRankingPage } from './pages/PlayerRankingPage'
import {
  hasViews,
  LEGAL_PATH,
  parseRoute,
  routeUrl,
  WATCHLIST_PATH,
  type Route,
} from './routing'
import { useWatchlist } from './watchlist'
import { StarIcon } from './components/Portrait'
import {
  SECTIONS,
  VIEW_ORDER,
  VIEWS,
  type AppSection,
  type SectionView,
} from './sections'
import { useTheme } from './theme'
import { TIERS, tierOf, type Tier } from './tiers'
import type { PlayerCollection } from './types'
import './App.css'

// Pages secondaires : téléchargées à part, juste après l'affichage de la première page.
const ScoutingPage = lazy(() =>
  import('./pages/ScoutingPage').then((m) => ({ default: m.ScoutingPage })),
)
const AssistantPage = lazy(() =>
  import('./pages/AssistantPage').then((m) => ({ default: m.AssistantPage })),
)
const MatchesPage = lazy(() =>
  import('./pages/MatchesPage').then((m) => ({ default: m.MatchesPage })),
)
const WatchlistPage = lazy(() =>
  import('./pages/WatchlistPage').then((m) => ({ default: m.WatchlistPage })),
)
const LegalPage = lazy(() =>
  import('./components/Legal').then((m) => ({ default: m.LegalPage })),
)
const pageLoading = <PageSkeleton label="Chargement de la page…" />

type Focus = { id: string; nonce: number }

/** Question envoyée à l'assistant depuis une autre page (portrait, accueil). */
export type AskAssistant = (question: string) => void

/** Sélection de Comparer d'une section ; l'état ne change pas si la sélection est identique. */
function withSelection(
  all: Partial<Record<AppSection, string[]>>,
  section: AppSection,
  ids: string[],
) {
  return (all[section] ?? []).join(',') === ids.join(',')
    ? all
    : { ...all, [section]: ids }
}

/** Vrai tant que la requête média est satisfaite (suit le redimensionnement). */
function useMediaQuery(query: string) {
  return useSyncExternalStore(
    (notify) => {
      const list = window.matchMedia(query)
      list.addEventListener('change', notify)
      return () => list.removeEventListener('change', notify)
    },
    () => window.matchMedia(query).matches,
  )
}

function App() {
  const [initial] = useState(() => parseRoute(window.location))
  const [activeSection, setActiveSection] = useState<AppSection>(initial.section)
  const [tier, setTier] = useState<Tier>(initial.tier)
  const [views, setViews] = useState<Partial<Record<AppSection, SectionView>>>(
    hasViews(initial.section) ? { [initial.section]: initial.view } : {},
  )
  const [focus, setFocus] = useState<Partial<Record<AppSection, Focus>>>(
    initial.id ? { [initial.section]: { id: initial.id, nonce: 0 } } : {},
  )
  const [question, setQuestion] = useState<{ text: string; nonce: number }>()
  // Onglet Matchs : match ouvert (sinon la liste) et joueur dont le détail est affiché
  const [matchFocus, setMatchFocus] = useState<{ id?: string; player?: string }>(
    initial.section === 'matches' ? { id: initial.id, player: initial.player } : {},
  )
  // Page hors onglets : adresse inconnue, mentions légales, liste de suivi.
  const [page, setPage] = useState<'notFound' | 'legal' | 'watchlist' | null>(
    initial.notFound
      ? 'notFound'
      : initial.legal
        ? 'legal'
        : initial.watchlist
          ? 'watchlist'
          : null,
  )
  // Vue Comparer : sélection affichée (écrite dans l'adresse) et sélection demandée
  // depuis l'extérieur (lien partagé, liste de suivi).
  const [compare, setCompare] = useState<Partial<Record<AppSection, string[]>>>(
    initial.compare ? { [initial.section]: initial.compare } : {},
  )
  const [compareRequest, setCompareRequest] = useState<
    Partial<Record<AppSection, { ids: string[]; nonce: number }>>
  >(initial.compare ? { [initial.section]: { ids: initial.compare, nonce: 0 } } : {})
  const watchlist = useWatchlist()
  // Petit écran : libellés courts dans le sélecteur de niveau
  const narrow = useMediaQuery('(max-width: 900px)')
  // Fonctions stables : Comparer les appelle à chaque changement de sélection.
  const selectPlayersCompare = useCallback(
    (ids: string[]) => setCompare((all) => withSelection(all, 'player-stats', ids)),
    [],
  )
  const selectClubsCompare = useCallback(
    (ids: string[]) => setCompare((all) => withSelection(all, 'club-stats', ids)),
    [],
  )
  const offPage = page !== null

  const { recents, remember } = useRecents()
  const { theme, toggle: toggleTheme } = useTheme()

  const {
    data: collection,
    error,
    loading,
    reload,
  } = useApi<PlayerCollection>(urls.squads(tier))
  // Photos des joueurs du niveau affiché : l'annuaire global n'en porte pas (trop lourd).
  const images = useMemo(
    () =>
      new Map(
        (collection?.leagues ?? []).flatMap((league) =>
          league.players.map((player) => [player.id, player.image_url] as const),
        ),
      ),
    [collection],
  )
  const directory = useDirectory(images)
  const currentSection =
    SECTIONS.find((section) => section.key === activeSection) ?? SECTIONS[0]
  const sectionViews = VIEWS[activeSection]
  const viewOf = (section: AppSection) => views[section] ?? VIEW_ORDER[0]
  const activeView = viewOf(activeSection)

  // --- adresse de la page : l'état de l'application s'y écrit, Retour la relit
  const route: Route = {
    section: activeSection,
    view: activeView,
    id: activeSection === 'matches' ? matchFocus.id : focus[activeSection]?.id,
    tier,
    compare: compare[activeSection],
    player: activeSection === 'matches' ? matchFocus.player : undefined,
  }
  const url =
    page === 'legal'
      ? LEGAL_PATH
      : page === 'watchlist'
        ? WATCHLIST_PATH
        : routeUrl(route)
  const firstSync = useRef(true)
  useEffect(() => {
    const here = window.location.pathname + window.location.search
    if (url === here || page === 'notFound') return // une adresse inconnue reste affichée telle quelle
    // Au chargement, on corrige l'adresse sans ajouter d'étape à l'historique.
    if (firstSync.current) window.history.replaceState(null, '', url)
    else window.history.pushState(null, '', url)
    firstSync.current = false
  }, [url, page])
  useEffect(() => {
    firstSync.current = false
  }, [])

  useEffect(() => {
    function restore() {
      const next = parseRoute(window.location)
      setPage(
        next.notFound
          ? 'notFound'
          : next.legal
            ? 'legal'
            : next.watchlist
              ? 'watchlist'
              : null,
      )
      if (next.compare) {
        const ids = next.compare
        setCompare((all) => ({ ...all, [next.section]: ids }))
        setCompareRequest((all) => ({
          ...all,
          [next.section]: { ids, nonce: Date.now() },
        }))
      }
      setActiveSection(next.section)
      // la fiche d'un match ne porte pas de niveau : on garde celui qui est choisi
      if (!(next.section === 'matches' && next.id)) setTier(next.tier)
      if (next.section === 'matches') setMatchFocus({ id: next.id, player: next.player })
      if (hasViews(next.section)) {
        setViews((all) => ({ ...all, [next.section]: next.view }))
        setFocus((all) => {
          if (next.view !== 'portrait') return all
          const { [next.section]: _, ...rest } = all
          return next.id
            ? { ...rest, [next.section]: { id: next.id, nonce: Date.now() } }
            : rest
        })
      }
      window.scrollTo({ top: 0, behavior: 'instant' })
    }
    window.addEventListener('popstate', restore)
    return () => window.removeEventListener('popstate', restore)
  }, [])

  // --- titre de l'onglet du navigateur
  const focusedName =
    route.id && activeView === 'portrait' ? directory.byId.get(route.id)?.name : undefined
  useEffect(() => {
    const parts = [
      focusedName,
      sectionViews && !focusedName ? sectionViews[activeView].label : null,
      activeSection === 'home' ? null : currentSection.label,
      'FootIQ',
    ]
    document.title =
      page === 'legal'
        ? 'Mentions légales et sources · FootIQ'
        : page === 'watchlist'
          ? 'Ma liste de suivi · FootIQ'
          : activeSection === 'home' && !offPage
            ? 'FootIQ · Le football décrypté par les données'
            : page === 'notFound'
              ? 'Page introuvable · FootIQ'
              : parts.filter(Boolean).join(' · ')
  }, [
    focusedName,
    activeSection,
    activeView,
    sectionViews,
    currentSection.label,
    offPage,
    page,
  ])

  /** Ouvre le portrait d'un joueur ou d'un club, en passant au bon niveau si besoin. */
  const openPortrait: OpenPortrait = (kind, id) => {
    setPage(null)
    const section: AppSection = kind === 'club' ? 'club-stats' : 'player-stats'
    const entityTier = directory.byId.get(id)?.tier
    if (entityTier && entityTier !== tier) setTier(entityTier)
    setFocus((all) => ({ ...all, [section]: { id, nonce: Date.now() } }))
    setViews((all) => ({ ...all, [section]: 'portrait' }))
    setActiveSection(section)
    remember(kind, id)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }

  /** Ouvre une vue d'une section (ex. les graphiques des joueurs). */
  function openView(section: AppSection, view: SectionView) {
    setPage(null)
    setViews((all) => ({ ...all, [section]: view }))
    setActiveSection(section)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }

  function openSection(section: AppSection) {
    setPage(null)
    if (section === 'matches') setMatchFocus({}) // l'onglet ramène à la liste
    setActiveSection(section)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }

  const ask: AskAssistant = (text) => {
    setQuestion({ text, nonce: Date.now() })
    openSection('assistant')
  }

  // Raccourci « / » : recherche globale, comme sur la plupart des grands sites.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const typing = target?.closest('input, textarea, select, [contenteditable="true"]')
      if (event.key !== '/' || typing || event.ctrlKey || event.metaKey || event.altKey)
        return
      const input = document.querySelector<HTMLInputElement>('.topbar-search input')
      if (input && input.offsetParent !== null) {
        event.preventDefault()
        input.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Les classements sont préparés dès que la première page est prête.
  useEffect(() => {
    if (!collection) return
    prefetch(urls.clubRanking(tier))
    prefetch(urls.playerRanking(tier))
    prefetch(urls.playerKeyStats(tier))
  }, [collection, tier])

  const mode = (section: AppSection) => (activeSection === section ? 'visible' : 'hidden')
  // Scouting et assistant couvrent tous les niveaux : le sélecteur ne s'y applique pas.
  // (ni sur les mentions légales et la page 404)
  const allTiers =
    offPage ||
    activeSection === 'scouting' ||
    activeSection === 'assistant' ||
    (activeSection === 'matches' && !!matchFocus.id)
  const recentEntries = recents.flatMap((item) => directory.byId.get(item.id) ?? [])
  const byKind = (kind: 'player' | 'club') =>
    directory.entries.filter((entry) => entry.kind === kind)

  return (
    <main className="app-shell">
      <a className="skip-link" href="#contenu">
        Aller au contenu
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <button
            className="brand"
            type="button"
            aria-label="FootIQ, accueil"
            onClick={() => openSection('home')}
          >
            <BrandMark />
            <span className="brand-name">
              Foot<span>IQ</span>
            </span>
          </button>
          <nav className="topbar-tabs" aria-label="Sections principales">
            {SECTIONS.map((section) => (
              <button
                key={section.key}
                className={`topbar-tab ${!offPage && activeSection === section.key ? 'active' : ''}`}
                type="button"
                aria-current={
                  !offPage && activeSection === section.key ? 'page' : undefined
                }
                onClick={() => openSection(section.key)}
              >
                <Icon name={section.icon} />
                <span className="tab-label">{section.label}</span>
              </button>
            ))}
          </nav>
          <div className="topbar-search">
            <kbd className="search-kbd" aria-hidden="true">
              /
            </kbd>
            <EntityPicker
              entities={directory.entries}
              label="Rechercher un joueur ou un club, tous niveaux"
              placeholder="Joueur ou club…"
              onPick={(entity) => {
                const found = directory.byId.get(entity.id)
                if (found) openPortrait(found.kind, found.id)
              }}
            />
          </div>
          <label
            className={`tier-select ${allTiers ? 'is-off' : ''}`}
            aria-hidden={allTiers}
            title="Les joueurs et clubs sont comparés à ceux de leur niveau"
          >
            <span className="tier-select-label">Niveau</span>
            <select
              value={tier}
              onChange={(event) => setTier(event.target.value as Tier)}
              aria-label="Niveau de compétition"
              tabIndex={allTiers ? -1 : undefined}
            >
              {TIERS.map((item) => (
                <option key={item.key} value={item.key}>
                  {narrow ? item.short : item.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className={`watch-toggle ${page === 'watchlist' ? 'is-active' : ''}`}
            onClick={() => {
              setPage('watchlist')
              window.scrollTo({ top: 0, behavior: 'instant' })
            }}
            aria-label={`Ma liste de suivi, ${watchlist.ids.length} joueur${watchlist.ids.length > 1 ? 's' : ''}`}
            title="Ma liste de suivi"
          >
            <StarIcon filled={watchlist.ids.length > 0} />
            {watchlist.ids.length > 0 && (
              <span className="watch-count">{watchlist.ids.length}</span>
            )}
          </button>
          <button
            type="button"
            className="theme-toggle"
            onClick={toggleTheme}
            aria-label={
              theme === 'dark' ? 'Passer en thème clair' : 'Passer en thème sombre'
            }
            title={theme === 'dark' ? 'Thème clair' : 'Thème sombre'}
          >
            {theme === 'dark' ? (
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11Z" />
              </svg>
            )}
          </button>
          <div className="topbar-meta">
            <span className="live-dot" />
            <span className="season-label">Saison {SEASON}</span>
          </div>
        </div>
      </header>

      <section className="page-content" id="contenu" tabIndex={-1}>
        {page === 'notFound' && <NotFound onHome={() => openSection('home')} />}
        {page === 'legal' && (
          <Suspense fallback={pageLoading}>
            <LegalPage />
          </Suspense>
        )}
        {page === 'watchlist' && (
          <ErrorBoundary resetKey={url}>
            <Suspense fallback={pageLoading}>
              <WatchlistPage
                onOpen={openPortrait}
                onCompare={(ids, idsTier) => {
                  setPage(null)
                  setTier(idsTier)
                  setCompare((all) => ({ ...all, 'player-stats': ids }))
                  setCompareRequest((all) => ({
                    ...all,
                    'player-stats': { ids, nonce: Date.now() },
                  }))
                  openView('player-stats', 'profile')
                }}
                onScout={() => openSection('scouting')}
              />
            </Suspense>
          </ErrorBoundary>
        )}
        {!offPage && activeSection !== 'home' && (
          <div className={`page-heading ${sectionViews ? 'is-compact' : ''}`}>
            <div className="heading-text">
              <p className="section-kicker">
                {allTiers ? 'Tous niveaux' : tierOf(tier).label} · {SEASON}
              </p>
              <h1>{currentSection.title}</h1>
              <p className="heading-copy">
                {sectionViews?.[activeView].copy ?? currentSection.copy}
              </p>
            </div>
          </div>
        )}

        {!offPage && sectionViews && (
          <nav className="view-tabs" aria-label={`Vues ${currentSection.label}`}>
            {VIEW_ORDER.map((view) => (
              <button
                key={view}
                type="button"
                aria-current={activeView === view ? 'page' : undefined}
                onClick={() => openView(activeSection, view)}
              >
                {sectionViews[view].label}
              </button>
            ))}
          </nav>
        )}

        {/* Seuls les joueurs et les clubs ont besoin des effectifs : l'accueil s'affiche sans. */}
        {!allTiers &&
          !offPage &&
          activeSection !== 'home' &&
          (loading ? (
            <PageSkeleton label={`Chargement des données ${tierOf(tier).of}…`} />
          ) : error ? (
            <section className="message-panel error-panel" role="alert">
              <div className="message-icon">!</div>
              <div>
                <h2>Les données ne sont pas disponibles</h2>
                <p>{error}</p>
                <p className="message-hint">
                  Vérifie que le backend tourne et que la synchronisation des joueurs est
                  terminée.
                </p>
                <button className="retry-button" onClick={reload}>
                  Réessayer
                </button>
              </div>
            </section>
          ) : null)}

        {/* Les pages restent montées : filtres conservés, changement d'onglet immédiat. */}
        <Activity mode={offPage ? 'hidden' : mode('home')}>
          <ErrorBoundary resetKey={url}>
            <HomePage
              tier={tier}
              search={directory.entries}
              recents={recentEntries}
              onOpen={openPortrait}
              onView={openView}
              onAsk={ask}
            />
          </ErrorBoundary>
        </Activity>
        {collection && (
          <>
            <Activity mode={offPage ? 'hidden' : mode('player-stats')}>
              <ErrorBoundary resetKey={url}>
                <PlayerRankingPage
                  collection={collection}
                  view={viewOf('player-stats')}
                  tier={tier}
                  focus={focus['player-stats']}
                  search={byKind('player')}
                  recents={recentEntries}
                  onOpen={openPortrait}
                  onAsk={ask}
                  compareRequest={compareRequest['player-stats']}
                  onCompare={selectPlayersCompare}
                />
              </ErrorBoundary>
            </Activity>
            <Activity mode={offPage ? 'hidden' : mode('club-stats')}>
              <ErrorBoundary resetKey={url}>
                <ClubRankingPage
                  collection={collection}
                  view={viewOf('club-stats')}
                  tier={tier}
                  focus={focus['club-stats']}
                  search={byKind('club')}
                  recents={recentEntries}
                  onOpen={openPortrait}
                  onAsk={ask}
                  compareRequest={compareRequest['club-stats']}
                  onCompare={selectClubsCompare}
                />
              </ErrorBoundary>
            </Activity>
          </>
        )}
        <Activity mode={offPage ? 'hidden' : mode('matches')}>
          <ErrorBoundary resetKey={url}>
            <Suspense fallback={pageLoading}>
              <MatchesPage
                tier={tier}
                leagues={collection?.leagues ?? []}
                matchId={matchFocus.id}
                player={matchFocus.player}
                onMatch={(id, player) => {
                  setMatchFocus({ id, player })
                  if (id) window.scrollTo({ top: 0, behavior: 'instant' })
                }}
                onPlayer={(player) => setMatchFocus((current) => ({ ...current, player }))}
                onOpen={openPortrait}
              />
            </Suspense>
          </ErrorBoundary>
        </Activity>
        {/* Scouting et assistant ne dépendent pas du niveau choisi : toujours montés. */}
        <Activity mode={offPage ? 'hidden' : mode('scouting')}>
          <ErrorBoundary resetKey={url}>
            <Suspense fallback={pageLoading}>
              <ScoutingPage onOpen={openPortrait} />
            </Suspense>
          </ErrorBoundary>
        </Activity>
        <Activity mode={offPage ? 'hidden' : mode('assistant')}>
          <ErrorBoundary resetKey={url}>
            <Suspense fallback={pageLoading}>
              <AssistantPage onOpen={openPortrait} question={question} />
            </Suspense>
          </ErrorBoundary>
        </Activity>
      </section>

      <SiteFooter
        onSection={openSection}
        onView={openView}
        onLegal={() => {
          setPage('legal')
          window.scrollTo({ top: 0, behavior: 'instant' })
        }}
      />
      <BackToTop />
    </main>
  )
}

export default App
