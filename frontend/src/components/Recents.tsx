import type { DirectoryEntry } from '../directory'
import { preload } from '../api'
import type { OpenPortrait } from './Portrait'
import { Crest } from './ui'

/** Fiches ouvertes récemment, pour y revenir en un clic. */
export function Recents({
  entries,
  onOpen,
  className = '',
}: {
  entries: DirectoryEntry[]
  onOpen: OpenPortrait
  className?: string
}) {
  if (entries.length === 0) return null
  return (
    <div className={`recents ${className}`}>
      <span className="recents-label">Récemment consultés</span>
      <ul>
        {entries.map((entry) => (
          <li key={entry.id}>
            <button
              type="button"
              {...preload(entry.kind, entry.id)}
              onClick={() => onOpen(entry.kind, entry.id)}
            >
              <Crest
                className={`recents-crest ${entry.kind}`}
                imageUrl={entry.imageUrl}
                fallback={entry.fallback}
              />
              {entry.name}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
