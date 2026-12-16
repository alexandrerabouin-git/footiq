import { useEffect, useState } from 'react'
import { SEASON } from '../api'
import type { AppSection, SectionView } from '../sections'
import { TIERS } from '../tiers'
import { BrandMark } from './ui'

const YEAR = new Date().getFullYear()

/** Bloc gris animé qui réserve la place d'un contenu en cours de chargement. */
export function Skeleton({
  width = '100%',
  height = 14,
  radius = 8,
  className = '',
}: {
  width?: number | string
  height?: number | string
  radius?: number
  className?: string
}) {
  return (
    <span
      className={`skeleton ${className}`}
      style={{ width, height, borderRadius: radius }}
      aria-hidden="true"
    />
  )
}

/** Chargement d'une page : la mise en page apparaît avant les données. */
export function PageSkeleton({ label }: { label: string }) {
  return (
    <section className="page-skeleton" aria-live="polite" aria-busy="true">
      <span className="sr-only">{label}</span>
      <div className="page-skeleton-hero">
        <Skeleton width="38%" height={34} />
        <Skeleton width="62%" />
        <Skeleton width="48%" />
      </div>
      <div className="page-skeleton-grid">
        {Array.from({ length: 6 }, (_, index) => (
          <div key={index} className="page-skeleton-card">
            <Skeleton width={44} height={44} radius={22} />
            <Skeleton width="70%" />
            <Skeleton width="45%" height={12} />
          </div>
        ))}
      </div>
    </section>
  )
}

/** Chargement d'un portrait : en-tête, chiffres clés, deux colonnes. */
export function PortraitSkeleton() {
  return (
    <div className="portrait-skeleton" aria-busy="true" aria-live="polite">
      <span className="sr-only">Analyse en cours…</span>
      <div className="portrait-skeleton-hero">
        <Skeleton width={96} height={96} radius={48} />
        <div>
          <Skeleton width={120} height={12} />
          <Skeleton width={260} height={32} />
          <Skeleton width={180} height={14} />
        </div>
      </div>
      <div className="portrait-skeleton-facts">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} height={112} radius={16} />
        ))}
      </div>
      <div className="portrait-skeleton-cols">
        <Skeleton height={320} radius={18} />
        <Skeleton height={320} radius={18} />
      </div>
    </div>
  )
}

/** Retour en haut de page, visible après un long défilement. */
export function BackToTop() {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const onScroll = () => setVisible(window.scrollY > 900)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  return (
    <button
      type="button"
      className={`back-to-top ${visible ? 'is-visible' : ''}`}
      aria-label="Revenir en haut de la page"
      tabIndex={visible ? 0 : -1}
      onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 19V5M5 12l7-7 7 7" />
      </svg>
    </button>
  )
}

/** Page affichée pour une adresse inconnue. */
export function NotFound({ onHome }: { onHome: () => void }) {
  return (
    <section className="not-found" aria-labelledby="not-found-title">
      <p className="not-found-code">404</p>
      <h1 id="not-found-title">Cette page n’existe pas</h1>
      <p>
        Le lien est peut-être incomplet, ou la page a changé d’adresse. Tu peux repartir
        de l’accueil ou chercher un joueur ou un club.
      </p>
      <button type="button" onClick={onHome}>
        Revenir à l’accueil
      </button>
    </section>
  )
}

type Go = {
  onSection: (section: AppSection) => void
  onView: (section: AppSection, view: SectionView) => void
  onLegal: () => void
}

/** Pied de page : navigation, périmètre des données, méthode. */
export function SiteFooter({ onSection, onView, onLegal }: Go) {
  const links: { label: string; action: () => void }[][] = [
    [
      { label: 'Portraits joueurs', action: () => onView('player-stats', 'portrait') },
      { label: 'Portraits clubs', action: () => onView('club-stats', 'portrait') },
      { label: 'Comparer des joueurs', action: () => onView('player-stats', 'profile') },
      { label: 'Classements', action: () => onView('player-stats', 'ranking') },
    ],
    [
      { label: 'Scouting', action: () => onSection('scouting') },
      { label: 'Assistant IA', action: () => onSection('assistant') },
      { label: 'Graphiques', action: () => onView('player-stats', 'chart') },
    ],
  ]
  return (
    <footer className="site-footer">
      <div className="site-footer-inner">
        <div className="site-footer-brand">
          <button
            type="button"
            className="site-footer-logo"
            onClick={() => onSection('home')}
          >
            <BrandMark />
            <span>
              Foot<span>IQ</span>
            </span>
          </button>
          <p>
            Portraits, rôles de jeu, classements et scouting fondés sur les statistiques
            de la saison {SEASON}.
          </p>
        </div>
        <nav className="site-footer-col" aria-label="Explorer">
          <h2>Explorer</h2>
          <ul>
            {links[0].map((link) => (
              <li key={link.label}>
                <button type="button" onClick={link.action}>
                  {link.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <nav className="site-footer-col" aria-label="Outils">
          <h2>Outils</h2>
          <ul>
            {links[1].map((link) => (
              <li key={link.label}>
                <button type="button" onClick={link.action}>
                  {link.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="site-footer-col">
          <h2>Championnats suivis</h2>
          <ul className="site-footer-tiers">
            {TIERS.map((tier) => (
              <li key={tier.key}>
                <strong>{tier.short}</strong>
                <span>{tier.leagues}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="site-footer-bottom">
        <span>
          © {YEAR} FootIQ · Saison {SEASON}
        </span>
        <span>
          Données mises à jour chaque semaine · Centiles calculés par poste et par niveau
        </span>
        <a
          href="/mentions-legales"
          className="site-footer-legal"
          onClick={(event) => {
            event.preventDefault()
            onLegal()
          }}
        >
          Mentions légales et sources
        </a>
      </div>
    </footer>
  )
}
