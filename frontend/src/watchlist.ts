import { useSyncExternalStore } from 'react'

/**
 * Liste de suivi : joueurs épinglés, enregistrés dans ce navigateur (aucun compte).
 * Un seul état partagé : épingler depuis le scouting met à jour le compteur du menu.
 */
const KEY = 'footiq-watchlist'
const MAX = 60
const listeners = new Set<() => void>()

function read(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(value) ? value.filter((id) => typeof id === 'string') : []
  } catch {
    return []
  }
}

let ids = read()

function write(next: string[]) {
  ids = next.slice(0, MAX)
  try {
    localStorage.setItem(KEY, JSON.stringify(ids))
  } catch {
    // stockage indisponible : la liste vaut pour la visite
  }
  listeners.forEach((listener) => listener())
}

// Un autre onglet a modifié la liste
window.addEventListener('storage', (event) => {
  if (event.key === KEY) {
    ids = read()
    listeners.forEach((listener) => listener())
  }
})

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useWatchlist() {
  const list = useSyncExternalStore(subscribe, () => ids)
  return {
    ids: list,
    has: (id: string) => list.includes(id),
    toggle: (id: string) =>
      write(list.includes(id) ? list.filter((item) => item !== id) : [id, ...list]),
    remove: (id: string) => write(list.filter((item) => item !== id)),
    clear: () => write([]),
  }
}
