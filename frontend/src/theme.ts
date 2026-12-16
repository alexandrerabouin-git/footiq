import { useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'footiq-theme'
const media = () => window.matchMedia?.('(prefers-color-scheme: dark)')

function stored(): Theme | null {
  try {
    const value = localStorage.getItem(KEY)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    return null
  }
}

const system = (): Theme => (media()?.matches ? 'dark' : 'light')

/**
 * Thème clair ou sombre. Sans choix enregistré, on suit le réglage du système (et ses
 * changements). Le thème est posé sur <html data-theme> ; un script dans index.html le
 * pose avant le premier affichage pour éviter un flash clair.
 */
export function useTheme() {
  const [choice, setChoice] = useState<Theme | null>(stored)
  const [fallback, setFallback] = useState<Theme>(system)
  const theme = choice ?? fallback

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  useEffect(() => {
    const query = media()
    if (!query) return
    const onChange = () => setFallback(system())
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])

  const toggle = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark'
    setChoice(next)
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // stockage indisponible (navigation privée) : le choix vaut pour la visite
    }
  }

  return { theme, toggle }
}
