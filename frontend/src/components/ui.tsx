import type { ReactNode } from 'react'

export type IconName = 'home' | 'shield' | 'player' | 'match' | 'scout' | 'chat'

const ICON_PATHS: Record<IconName, ReactNode> = {
  home: <path d="M4 11 12 4l8 7M6 9.5V20h4.5v-5h3v5H18V9.5" />,
  shield: <path d="M12 3 4 6v6c0 4 3 7 8 9 5-2 8-5 8-9V6ZM12 3v18M4 11h16" />,
  player: <path d="M8 3 3 6l2 5 2-1v11h10V10l2 1 2-5-5-3a4 4 0 0 1-8 0Z" />,
  match: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="1.5" />
      <path d="M12 5v14M3 9.5h3v5H3M21 9.5h-3v5h3" />
      <circle cx="12" cy="12" r="2.2" />
    </>
  ),
  chat: (
    <path d="M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H10l-5 4v-4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1ZM8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01" />
  ),
  scout: (
    <>
      <circle cx="6.5" cy="15.5" r="3.5" />
      <circle cx="17.5" cy="15.5" r="3.5" />
      <path d="M10 15.5h4M4 13l2-7h3l1 6M20 13l-2-7h-3l-1 6" />
    </>
  ),
}

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {ICON_PATHS[name]}
    </svg>
  )
}

/** Logo : un rond central traversé par un histogramme. */
export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 40 40" aria-hidden="true" focusable="false">
      <rect width="40" height="40" rx="11" fill="#4f46e5" />
      <path d="M20 0v7M20 33v7" stroke="#f2f6ec" strokeWidth="2" />
      <circle cx="20" cy="20" r="13" fill="none" stroke="#f2f6ec" strokeWidth="2" />
      <path
        d="M15 25v-5M20 25V14M25 25v-8"
        stroke="#f2cf4a"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  )
}

/** Tracé d'un terrain de 105 × 68 m, utilisé en décor. */
export function PitchLines({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="-1 -1 107 70"
      fill="none"
      stroke="currentColor"
      strokeWidth="0.35"
      aria-hidden="true"
      focusable="false"
    >
      <rect width="105" height="68" />
      <path d="M52.5 0v68M0 13.84h16.5v40.32H0M0 24.84h5.5v18.32H0M105 13.84H88.5v40.32H105M105 24.84h-5.5v18.32h5.5" />
      <circle cx="52.5" cy="34" r="9.15" />
      <path d="M16.5 26.69a9.15 9.15 0 0 1 0 14.62M88.5 26.69a9.15 9.15 0 0 0 0 14.62" />
      <path d="M0 1a1 1 0 0 0 1-1M104 0a1 1 0 0 0 1 1M0 67a1 1 0 0 1 1 1M104 68a1 1 0 0 1 1-1" />
      <g fill="currentColor" stroke="none">
        <circle cx="52.5" cy="34" r="0.6" />
        <circle cx="11" cy="34" r="0.5" />
        <circle cx="94" cy="34" r="0.5" />
      </g>
    </svg>
  )
}

/** Image avec initiales en secours si elle est absente ou illisible. */
export function Crest({
  className,
  imageUrl,
  fallback,
}: {
  className: string
  imageUrl: string | null | undefined
  fallback: string
}) {
  return (
    <span className={className}>
      <span>{fallback}</span>
      {imageUrl && (
        <img
          key={imageUrl}
          src={imageUrl}
          alt=""
          loading="lazy"
          onError={(event) => {
            event.currentTarget.style.display = 'none'
          }}
        />
      )}
    </span>
  )
}

export function ResultsBar({
  wins,
  draws,
  losses,
}: {
  wins: number
  draws: number
  losses: number
}) {
  if (wins + draws + losses === 0) return null
  const results = [
    { key: 'wins', label: 'Victoires', value: wins },
    { key: 'draws', label: 'Nuls', value: draws },
    { key: 'losses', label: 'Défaites', value: losses },
  ]
  return (
    <div className="results">
      <div className="results-track" aria-hidden="true">
        {results.map(
          (item) =>
            item.value > 0 && (
              <span
                key={item.key}
                className={item.key}
                style={{ flexGrow: item.value }}
              />
            ),
        )}
      </div>
      <dl className="results-legend">
        {results.map((item) => (
          <div key={item.key} className={item.key}>
            <dt>{item.label}</dt>
            <dd>{item.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

export type PodiumEntry = {
  id: string
  name: string
  detail: string
  detailImageUrl?: string | null
  imageUrl: string | null
  fallback: string
  value: string
}

export function Podium({
  entries,
  label,
  round,
  onPick,
}: {
  entries: PodiumEntry[]
  label: string
  round?: boolean
  /** Ouvre la fiche du joueur ou du club cliqué. */
  onPick?: (id: string) => void
}) {
  return (
    <div className="podium-wrap">
      <PitchLines className="podium-pitch" />
      <p className="podium-label">{label}</p>
      <ol className="podium">
        {entries.map((entry, index) => (
          <li key={entry.id} className={`podium-step step-${index + 1}`}>
            <Crest
              className={`podium-crest ${round ? 'round' : ''}`}
              imageUrl={entry.imageUrl}
              fallback={entry.fallback}
            />
            {onPick ? (
              <button
                type="button"
                className="podium-name podium-link"
                onClick={() => onPick(entry.id)}
              >
                {entry.name}
              </button>
            ) : (
              <strong className="podium-name">{entry.name}</strong>
            )}
            <span className="podium-detail">
              {entry.detailImageUrl && <img src={entry.detailImageUrl} alt="" />}
              {entry.detail}
            </span>
            <span className="podium-block">
              <span className="podium-rank">{index + 1}</span>
              <span className="podium-value">{entry.value}</span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

export function ValueBar({ value, max }: { value: number; max: number }) {
  const width = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0
  return (
    <span className="value-bar" aria-hidden="true">
      <span style={{ width: `${width}%` }} />
    </span>
  )
}
