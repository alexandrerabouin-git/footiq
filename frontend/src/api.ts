import { useEffect, useState } from 'react'
import { PLAYER_STAT_KEYS } from './stats'
import type { Tier } from './tiers'

export const SEASON = '2026/2027'

const season = `season=${encodeURIComponent(SEASON)}`

export const urls = {
  squads: (tier: Tier) => `/api/players/top-5-leagues?${season}&tier=${tier}`,
  clubRanking: (tier: Tier) =>
    `/api/teams/top-5-leagues/season-stats?${season}&tier=${tier}`,
  playerRanking: (tier: Tier) =>
    `/api/players/top-5-leagues/ranking?${season}&tier=${tier}&stats=${encodeURIComponent(PLAYER_STAT_KEYS.join(','))}`,
  player: (id: string) => `/api/players/${encodeURIComponent(id)}/season-stats?${season}`,
  home: (tier: Tier) => `/api/analysis/home?tier=${tier}`,
  playerKeyStats: (tier: Tier) => `/api/analysis/players/key-stats?tier=${tier}`,
  playerPortrait: (id: string) => `/api/analysis/players/${encodeURIComponent(id)}`,
  directory: '/api/analysis/directory',
  playerSeason: (id: string) => `/api/analysis/players/${encodeURIComponent(id)}/season`,
  teamSeason: (id: string) => `/api/analysis/teams/${encodeURIComponent(id)}/season`,
  teamNetwork: (id: string) => `/api/analysis/teams/${encodeURIComponent(id)}/network`,
  playerCards: (ids: string[]) =>
    `/api/analysis/players/cards?ids=${ids.map(encodeURIComponent).join(',')}`,
  scoutOptions: '/api/analysis/scouting/options',
  scoutPlayers: '/api/analysis/scouting/players',
  scout: (query: string) => `/api/analysis/scouting?${query}`,
  matches: (league: string) =>
    `/api/analysis/matches?league=${encodeURIComponent(league)}`,
  match: (id: string) => `/api/analysis/matches/${encodeURIComponent(id)}`,
  clubPortrait: (id: string) => `/api/analysis/teams/${encodeURIComponent(id)}`,
  team: (id: string, league: string) =>
    `/api/teams/${encodeURIComponent(id)}/season-stats` +
    `?league_key=${encodeURIComponent(league)}&${season}`,
}

/**
 * Données « périmées tout de suite affichées, puis rafraîchies » : une page déjà vue (dans
 * cette visite ou une précédente) s'affiche sans attendre, et la version du serveur la
 * remplace discrètement si elle a changé (les données ne bougent qu'une fois par semaine).
 */

/** Au-delà, une donnée affichée est revérifiée auprès du serveur (en arrière-plan). */
const FRESH_MS = 5 * 60 * 1000
const MAX_ENTRIES = 80
/** Réponses gardées dans le navigateur d'une visite à l'autre. */
const MAX_STORED = 120
/** Une version du site = un tiroir : jamais de données au format d'une ancienne version. */
const STORE = `footiq-api-${import.meta.env.VITE_BUILD_ID ?? 'dev'}`

type Entry = {
  at: number
  promise: Promise<unknown>
  data?: unknown
  etag?: string | null
  checking?: boolean
}
type Fetched = { data: unknown; etag: string | null }

const cache = new Map<string, Entry>()
const listeners = new Map<string, Set<(data: unknown) => void>>()

let opened: Promise<Cache | null> | null = null

/** Tiroir du navigateur (Cache Storage), absent hors HTTPS ou en navigation restreinte. */
function store(): Promise<Cache | null> {
  opened ??= (async () => {
    if (typeof caches === 'undefined' || !window.isSecureContext) return null
    try {
      for (const name of await caches.keys())
        if (name.startsWith('footiq-api-') && name !== STORE) void caches.delete(name)
      return await caches.open(STORE)
    } catch {
      return null
    }
  })()
  return opened
}

async function readStored(url: string): Promise<Fetched | undefined> {
  const drawer = await store()
  if (!drawer) return undefined
  try {
    const response = await drawer.match(url, { ignoreVary: true })
    if (!response) return undefined
    return { data: await response.json(), etag: response.headers.get('etag') }
  } catch {
    return undefined
  }
}

async function save(url: string, text: string, etag: string | null) {
  const drawer = await store()
  if (!drawer) return
  try {
    const headers: Record<string, string> = { 'content-type': 'application/json' }
    if (etag) headers.etag = etag
    await drawer.delete(url)
    await drawer.put(url, new Response(text, { headers }))
    const keys = await drawer.keys() // du plus ancien au plus récent
    for (const old of keys.slice(0, Math.max(0, keys.length - MAX_STORED)))
      await drawer.delete(old)
  } catch {
    // stockage plein ou refusé : le site marche sans
  }
}

async function request(url: string): Promise<Fetched> {
  const response = await fetch(url)
  const text = await response.text()
  let payload: unknown = null
  try {
    payload = JSON.parse(text)
  } catch {
    payload = null
  }
  if (!response.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail
    throw new Error(
      typeof detail === 'string'
        ? detail
        : `Impossible de charger les données (${response.status}).`,
    )
  }
  const etag = response.headers.get('etag')
  void save(url, text, etag)
  return { data: payload, etag }
}

/** Vérifie auprès du serveur ; prévient les pages abonnées si la donnée a changé. */
function revalidate(url: string, entry: Entry) {
  if (entry.checking) return
  entry.checking = true
  entry.at = Date.now()
  request(url)
    .then(
      (fresh) => {
        if (fresh.etag && fresh.etag === entry.etag) return
        entry.data = fresh.data
        entry.etag = fresh.etag
        entry.promise = Promise.resolve(fresh.data)
        listeners.get(url)?.forEach((notify) => notify(fresh.data))
      },
      () => undefined, // hors ligne ou serveur occupé : on garde ce qu'on a
    )
    .finally(() => {
      entry.checking = false
    })
}

function load(url: string): Promise<unknown> {
  const existing = cache.get(url)
  if (existing) {
    if (existing.data !== undefined && Date.now() - existing.at > FRESH_MS)
      revalidate(url, existing)
    return existing.promise
  }

  const entry: Entry = { at: Date.now(), promise: Promise.resolve() }
  entry.promise = (async () => {
    const stored = await readStored(url)
    if (stored) {
      entry.data = stored.data
      entry.etag = stored.etag
      revalidate(url, entry)
      return stored.data
    }
    const fresh = await request(url)
    entry.data = fresh.data
    entry.etag = fresh.etag
    return fresh.data
  })()
  cache.set(url, entry)
  entry.promise.catch(() => {
    if (cache.get(url) === entry) cache.delete(url)
  })
  const oldest = cache.keys().next().value
  if (cache.size > MAX_ENTRIES && oldest !== undefined) cache.delete(oldest)
  return entry.promise
}

/** Charge à l'avance ; une erreur éventuelle sera affichée par la page. */
export function prefetch(url: string) {
  load(url).catch(() => undefined)
}

let hoverTimer: number | undefined

/**
 * À poser sur un bouton qui ouvre une fiche : survolée un instant (ou atteinte au clavier),
 * la fiche commence à se charger avant le clic.
 */
export function preload(kind: 'player' | 'club', id: string | null | undefined) {
  if (!id) return {}
  const start = () => {
    const wanted =
      kind === 'player'
        ? [urls.playerPortrait(id), urls.playerSeason(id)]
        : [urls.clubPortrait(id), urls.teamSeason(id), urls.teamNetwork(id)]
    wanted.forEach(prefetch)
  }
  return {
    onPointerEnter: () => {
      window.clearTimeout(hoverTimer)
      hoverTimer = window.setTimeout(start, 90)
    },
    onPointerLeave: () => window.clearTimeout(hoverTimer),
    onFocus: start,
  }
}

type ApiState<T> = { url: string | null; data: T | null; error: string | null }

export function useApi<T>(url: string | null) {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<ApiState<T>>({ url: null, data: null, error: null })

  useEffect(() => {
    if (!url) return
    let active = true
    const notify = (data: unknown) => {
      if (active) setState({ url, data: data as T, error: null })
    }
    let subscribed = listeners.get(url)
    if (!subscribed) listeners.set(url, (subscribed = new Set()))
    subscribed.add(notify)
    load(url).then(notify, (error: unknown) => {
      if (active) {
        setState({
          url,
          data: null,
          error:
            error instanceof Error ? error.message : 'Une erreur inattendue est survenue.',
        })
      }
    })
    return () => {
      active = false
      subscribed.delete(notify)
      if (subscribed.size === 0) listeners.delete(url)
    }
  }, [url, attempt])

  const current = state.url === url ? state : null
  // Déjà en mémoire : affiché dès le premier rendu, sans écran de chargement.
  const cached = url && !current ? (cache.get(url)?.data as T | undefined) : undefined
  const data = current?.data ?? cached ?? null
  const error = current?.error ?? null

  return {
    data,
    error,
    loading: url !== null && data === null && error === null,
    reload: () => {
      if (url) cache.delete(url)
      setState({ url: null, data: null, error: null })
      setAttempt((value) => value + 1)
    },
  }
}
