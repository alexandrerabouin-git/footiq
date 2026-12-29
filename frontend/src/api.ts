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

/** Durée pendant laquelle une réponse est réutilisée sans nouvelle requête. */
const FRESH_MS = 5 * 60 * 1000
const MAX_ENTRIES = 60

type Entry = { at: number; promise: Promise<unknown>; data?: unknown }

const cache = new Map<string, Entry>()

function freshEntry(url: string) {
  const entry = cache.get(url)
  return entry && Date.now() - entry.at < FRESH_MS ? entry : undefined
}

async function request(url: string): Promise<unknown> {
  const response = await fetch(url)
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(
      typeof payload?.detail === 'string'
        ? payload.detail
        : `Impossible de charger les données (${response.status}).`,
    )
  }
  return payload
}

function load(url: string): Promise<unknown> {
  const existing = freshEntry(url)
  if (existing) return existing.promise

  const entry: Entry = { at: Date.now(), promise: request(url) }
  cache.delete(url)
  cache.set(url, entry)
  entry.promise.then(
    (data) => {
      entry.data = data
    },
    () => {
      if (cache.get(url) === entry) cache.delete(url)
    },
  )
  const oldest = cache.keys().next().value
  if (cache.size > MAX_ENTRIES && oldest !== undefined) cache.delete(oldest)
  return entry.promise
}

/** Charge à l'avance ; une erreur éventuelle sera affichée par la page. */
export function prefetch(url: string) {
  load(url).catch(() => undefined)
}

type ApiState<T> = { url: string | null; data: T | null; error: string | null }

export function useApi<T>(url: string | null) {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<ApiState<T>>({ url: null, data: null, error: null })

  useEffect(() => {
    if (!url) return
    let active = true
    load(url).then(
      (data) => {
        if (active) setState({ url, data: data as T, error: null })
      },
      (error: unknown) => {
        if (active) {
          setState({
            url,
            data: null,
            error:
              error instanceof Error
                ? error.message
                : 'Une erreur inattendue est survenue.',
          })
        }
      },
    )
    return () => {
      active = false
    }
  }, [url, attempt])

  const current = state.url === url ? state : null
  const cached = url && !current ? (freshEntry(url)?.data as T | undefined) : undefined
  const data = current?.data ?? cached ?? null
  const error = current?.error ?? null

  return {
    data,
    error,
    loading: url !== null && data === null && error === null,
    reload: () => {
      setState({ url: null, data: null, error: null })
      setAttempt((value) => value + 1)
    },
  }
}
