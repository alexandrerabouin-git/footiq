/**
 * Clé de démo : ouvrir le site avec ?cle=… l'enregistre dans ce navigateur et lève la limite
 * de questions à l'assistant (pratique en entretien). L'adresse est nettoyée aussitôt pour
 * que la clé ne reste pas dans l'historique ni dans un lien partagé.
 */
const KEY = 'footiq-key'

export function captureDemoKey() {
  try {
    const url = new URL(window.location.href)
    const key = url.searchParams.get('cle')
    if (!key) return
    if (key === 'off') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, key)
    url.searchParams.delete('cle')
    window.history.replaceState(null, '', url.pathname + url.search + url.hash)
  } catch {
    // stockage indisponible : la limite normale s'applique
  }
}

/** En-tête à joindre aux appels de l'assistant. */
export function demoHeaders(): Record<string, string> {
  try {
    const key = localStorage.getItem(KEY)
    return key ? { 'X-FootIQ-Key': key } : {}
  } catch {
    return {}
  }
}
