import { urls, useApi } from '../api'
import type { OpenPortrait } from '../components/Portrait'
import { StarIcon } from '../components/Portrait'
import { Crest } from '../components/ui'
import { formatNumber, initials, percentileColor } from '../format'
import { formatEuros } from '../profile'
import { TIERS, tierOf, type Tier } from '../tiers'
import type { PlayerCard } from '../types'
import { useWatchlist } from '../watchlist'

const MAX_COMPARED = 5

/** Liste de suivi : les joueurs épinglés depuis le scouting ou les fiches. */
export function WatchlistPage({
  onOpen,
  onCompare,
  onScout,
}: {
  onOpen: OpenPortrait
  onCompare: (ids: string[], tier: Tier) => void
  onScout: () => void
}) {
  const watch = useWatchlist()
  const { data, loading, error } = useApi<PlayerCard[]>(
    watch.ids.length ? urls.playerCards(watch.ids) : null,
  )
  // l'ordre de la liste (dernier épinglé en premier), même pendant un rechargement
  const cards = (data ?? []).filter((card) => watch.ids.includes(card.id))
  const byTier = TIERS.map((tier) => ({
    tier,
    cards: cards.filter((card) => card.tier === tier.key),
  })).filter((group) => group.cards.length)

  return (
    <section className="watchlist" aria-labelledby="watchlist-title">
      <header className="watchlist-head">
        <div>
          <p className="section-kicker">Enregistrée dans ce navigateur</p>
          <h1 id="watchlist-title">Ma liste de suivi</h1>
          <p className="heading-copy">
            Les joueurs que tu as épinglés depuis le scouting ou leur fiche, avec leur
            rôle, leur indice de niveau et leurs points forts. Aucun compte : la liste
            reste sur cet appareil.
          </p>
        </div>
        {watch.ids.length > 0 && (
          <button type="button" className="watchlist-clear" onClick={watch.clear}>
            Vider la liste
          </button>
        )}
      </header>

      {!watch.ids.length ? (
        <div className="watchlist-empty">
          <span className="watchlist-empty-icon" aria-hidden="true">
            <StarIcon filled={false} />
          </span>
          <h2>Aucun joueur suivi pour l’instant</h2>
          <p>
            Clique sur l’étoile d’un joueur dans le scouting, ou sur « Suivre » dans sa
            fiche, pour le retrouver ici.
          </p>
          <button type="button" className="home-cta" onClick={onScout}>
            Ouvrir le scouting →
          </button>
        </div>
      ) : loading && !data ? (
        <div className="viz-loading" aria-busy="true" />
      ) : error ? (
        <p className="portrait-hint">La liste n’a pas pu être chargée : {error}</p>
      ) : (
        byTier.map(({ tier, cards: group }) => (
          <section key={tier.key} className="watchlist-group">
            <div className="watchlist-group-head">
              <h2>
                {tier.label} <small>{group.length}</small>
              </h2>
              {group.length > 1 && (
                <button
                  type="button"
                  className="portrait-action primary"
                  onClick={() =>
                    onCompare(
                      group.slice(0, MAX_COMPARED).map((card) => card.id),
                      tier.key,
                    )
                  }
                >
                  Comparer{' '}
                  {group.length > MAX_COMPARED
                    ? `les ${MAX_COMPARED} premiers`
                    : 'ces joueurs'}
                </button>
              )}
            </div>
            <ul className="watchlist-grid">
              {group.map((card) => (
                <li key={card.id} className="watch-card">
                  <div className="watch-card-head">
                    <Crest
                      className="ranking-entity-icon ranking-player-icon"
                      imageUrl={card.image_url}
                      fallback={initials(card.name)}
                    />
                    <div className="watch-card-id">
                      <strong>{card.name}</strong>
                      <small>
                        {card.position_detail}
                        {card.team && ` · ${card.team}`}
                      </small>
                      <small>
                        <span className={`scout-tier tier-${card.tier}`}>
                          {tierOf(card.tier).short}
                        </span>{' '}
                        {card.league}
                      </small>
                    </div>
                    {card.index !== null && (
                      <div
                        className="watch-index"
                        title="Indice : moyenne pondérée des centiles sur les stats clés du poste"
                      >
                        <strong>{card.index}</strong>
                        <small>indice</small>
                      </div>
                    )}
                  </div>
                  {card.role && (
                    <p className="scout-role">
                      <strong>{card.role}</strong>
                    </p>
                  )}
                  <p className="scout-facts">
                    {[
                      card.age !== null && `${card.age} ans`,
                      card.market_value_eur && formatEuros(card.market_value_eur),
                      card.contract_until && `contrat ${card.contract_until.slice(0, 4)}`,
                      `${formatNumber(card.playing_time_pct, 0)} % du temps de jeu`,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                  <ul className="scout-qualities">
                    {card.top.map((stat) => (
                      <li key={stat.key}>
                        <span>{stat.label}</span>
                        <span className="scout-bar" aria-hidden="true">
                          <span
                            style={{
                              width: `${stat.percentile}%`,
                              background: percentileColor(stat.percentile),
                            }}
                          />
                        </span>
                        <b>{stat.percentile}</b>
                      </li>
                    ))}
                  </ul>
                  <div className="scout-actions">
                    <button type="button" onClick={() => onOpen('player', card.id)}>
                      Portrait
                    </button>
                    <button
                      type="button"
                      className="scout-pin is-on"
                      aria-label={`Retirer ${card.name} de ma liste`}
                      title="Retirer de ma liste"
                      onClick={() => watch.remove(card.id)}
                    >
                      <StarIcon filled />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </section>
  )
}
