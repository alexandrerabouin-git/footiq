import { useMemo, useState } from 'react'
import { urls, useApi } from './api'
import type { ProfileEntity } from './components/ProfileExplorer'
import type { PortraitKind } from './components/Portrait'
import { initials } from './format'
import { tierOf, type Tier } from './tiers'

/** Annuaire de tous les joueurs et clubs, tous niveaux : recherche globale, niveau d'une fiche. */
type DirectoryResponse = {
  players: {
    id: string
    name: string
    team: string | null
    league: string | null
    tier: Tier
    position: string | null
  }[]
  clubs: {
    id: string
    name: string
    league: string
    tier: Tier
    image_url: string | null
  }[]
}

export type DirectoryEntry = ProfileEntity & { kind: PortraitKind; tier: Tier }

/** `images` : photos connues (joueurs du niveau affiché), l'annuaire n'en porte pas. */
export function useDirectory(images: Map<string, string | null>) {
  const { data } = useApi<DirectoryResponse>(urls.directory)
  return useMemo(() => {
    const clubs: DirectoryEntry[] = (data?.clubs ?? []).map((club) => ({
      kind: 'club',
      id: club.id,
      name: club.name,
      detail: `Club · ${club.league} · ${tierOf(club.tier).short}`,
      imageUrl: club.image_url,
      fallback: initials(club.name),
      cohort: 'club',
      inCohort: true,
      tier: club.tier,
    }))
    const players: DirectoryEntry[] = (data?.players ?? []).map((player) => ({
      kind: 'player',
      id: player.id,
      name: player.name,
      detail: [player.position, player.team, tierOf(player.tier).short]
        .filter(Boolean)
        .join(' · '),
      imageUrl: images.get(player.id) ?? null,
      fallback: initials(player.name),
      cohort: player.position ?? '',
      inCohort: true,
      tier: player.tier,
    }))
    // Clubs d'abord : « Lens » doit proposer le club avant les joueurs au nom proche.
    const entries = [...clubs, ...players]
    return { entries, byId: new Map(entries.map((entry) => [entry.id, entry])) }
  }, [data, images])
}

const RECENTS_KEY = 'footiq-recents'
const MAX_RECENTS = 8

type Recent = { kind: PortraitKind; id: string }

function readRecents(): Recent[] {
  try {
    const saved = JSON.parse(localStorage.getItem(RECENTS_KEY) ?? '[]')
    return Array.isArray(saved) ? saved.slice(0, MAX_RECENTS) : []
  } catch {
    return []
  }
}

/** Dernières fiches ouvertes, gardées dans ce navigateur. */
export function useRecents() {
  const [recents, setRecents] = useState<Recent[]>(readRecents)

  function remember(kind: PortraitKind, id: string) {
    setRecents((current) => {
      const next = [{ kind, id }, ...current.filter((item) => item.id !== id)].slice(
        0,
        MAX_RECENTS,
      )
      try {
        localStorage.setItem(RECENTS_KEY, JSON.stringify(next))
      } catch {
        // stockage indisponible : l'historique reste en mémoire
      }
      return next
    })
  }

  return { recents, remember }
}
