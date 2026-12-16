import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { urls, useApi } from '../api'
import { StarIcon, type OpenPortrait } from '../components/Portrait'
import { useWatchlist } from '../watchlist'
import { EntityPicker, type ProfileEntity } from '../components/ProfileExplorer'
import { Crest } from '../components/ui'
import { initials } from '../format'
import { countryName, formatEuros } from '../profile'
import { TIERS, tierOf, type Tier } from '../tiers'
import type { ScoutIndexPlayer, ScoutOptions, ScoutResponse, ScoutResult } from '../types'

type Sort = 'match' | 'value_asc' | 'value_desc' | 'age_asc' | 'minutes_desc'

type Filters = {
  ref: ScoutIndexPlayer | null
  group: string
  role: string
  roleSecondary: boolean
  qualities: Record<string, number>
  tiers: Tier[]
  leagues: string[]
  ageMin: number | null
  ageMax: number | null
  valueMin: number | null
  valueMax: number | null
  contractMax: number | null
  foot: '' | 'left' | 'right' | 'both'
  nationality: string
  heightMin: number | null
  minPlaying: number
  sort: Sort
}

const EMPTY: Filters = {
  ref: null,
  group: 'Ailier',
  role: '',
  roleSecondary: false,
  qualities: {},
  tiers: [],
  leagues: [],
  ageMin: null,
  ageMax: null,
  valueMin: null,
  valueMax: null,
  contractMax: null,
  foot: '',
  nationality: '',
  heightMin: null,
  minPlaying: 20,
  sort: 'match',
}

/** Grand poste de chaque groupe : une référence se compare à son grand poste. */
const CATEGORY: Record<string, string> = {
  Gardien: 'Gardien',
  'Défenseur central': 'Défenseur',
  Latéral: 'Défenseur',
  'Milieu central': 'Milieu',
  'Milieu offensif': 'Milieu',
  Ailier: 'Attaquant',
  'Avant-centre': 'Attaquant',
}

const LEVELS = [50, 60, 70, 80, 90]
const THIS_YEAR = new Date().getFullYear()
const CONTRACT_YEARS = [0, 1, 2, 3].map((n) => THIS_YEAR + n)
const SORTS: { key: Sort; label: string }[] = [
  { key: 'match', label: 'Correspondance' },
  { key: 'age_asc', label: 'Plus jeunes' },
  { key: 'value_asc', label: 'Moins chers' },
  { key: 'value_desc', label: 'Plus chers' },
  { key: 'minutes_desc', label: 'Plus de minutes' },
]
const FEET = { left: 'Gauche', right: 'Droit', both: 'Les deux' } as const

function queryOf(f: Filters) {
  const q = new URLSearchParams()
  if (f.ref) q.set('ref', f.ref.id)
  if (f.group) q.set('group', f.group)
  if (f.role) q.set('role', f.role)
  if (f.role && f.roleSecondary) q.set('role_secondary', 'true')
  const qualities = Object.entries(f.qualities)
  if (qualities.length)
    q.set('qualities', qualities.map(([k, v]) => `${k}:${v}`).join(','))
  if (f.tiers.length) q.set('tiers', f.tiers.join(','))
  if (f.leagues.length) q.set('leagues', f.leagues.join(','))
  const numbers: [string, number | null][] = [
    ['age_min', f.ageMin],
    ['age_max', f.ageMax],
    ['value_min', f.valueMin],
    ['value_max', f.valueMax],
    ['contract_max', f.contractMax],
    ['height_min', f.heightMin],
  ]
  for (const [key, value] of numbers) if (value !== null) q.set(key, String(value))
  if (f.foot) q.set('foot', f.foot)
  if (f.nationality) q.set('nationality', f.nationality)
  q.set('min_playing', String(f.minPlaying))
  q.set('sort', f.sort)
  q.set('limit', '40')
  return q.toString()
}

/** Valeur de l'URL après une courte pause : pas de requête à chaque touche. */
function useDebounced<T>(value: T, delay: number) {
  const [current, setCurrent] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setCurrent(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return current
}

function NumberField({
  label,
  value,
  onChange,
  placeholder,
  step = 1,
}: {
  label: string
  value: number | null
  onChange: (value: number | null) => void
  placeholder: string
  step?: number
}) {
  return (
    <input
      type="number"
      min={0}
      step={step}
      inputMode="decimal"
      aria-label={label}
      placeholder={placeholder}
      value={value ?? ''}
      onChange={(event) => {
        const next = event.target.valueAsNumber
        onChange(Number.isFinite(next) ? next : null)
      }}
    />
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="scout-field">
      <span className="scout-label">{label}</span>
      {children}
    </div>
  )
}

function Chip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button type="button" className="scout-chip" aria-pressed={pressed} onClick={onClick}>
      {children}
    </button>
  )
}

const toggle = <T,>(list: T[], item: T) =>
  list.includes(item) ? list.filter((x) => x !== item) : [...list, item]

function ResultCard({
  r,
  hasReference,
  onOpen,
  onReference,
}: {
  r: ScoutResult
  hasReference: boolean
  onOpen: OpenPortrait
  onReference: () => void
}) {
  const facts = [
    r.age !== null && `${r.age} ans`,
    r.market_value_eur && formatEuros(r.market_value_eur),
    r.contract_until && `contrat ${r.contract_until.slice(0, 4)}`,
    r.foot && `pied ${FEET[r.foot as keyof typeof FEET]?.toLowerCase() ?? r.foot}`,
    r.height_cm && `${r.height_cm} cm`,
    r.nationality && countryName(r.nationality),
  ].filter(Boolean)
  const scoreLabel = hasReference && r.fit === null ? 'similarité' : 'correspondance'
  const watch = useWatchlist()
  const pinned = watch.has(r.id)
  return (
    <li className="scout-card">
      <div className="scout-card-head">
        <Crest
          className="ranking-entity-icon ranking-player-icon"
          imageUrl={r.image_url}
          fallback={initials(r.name)}
        />
        <div className="scout-card-id">
          <strong>{r.name}</strong>
          <small>
            {r.position_detail} · {r.team}
          </small>
          <small>
            <span className={`scout-tier tier-${r.tier}`}>{tierOf(r.tier).short}</span>{' '}
            {r.league}
          </small>
        </div>
        {r.match !== null && (
          <div className="scout-score" title={`Score de ${scoreLabel}`}>
            <strong>{r.match}</strong>
            <small>{scoreLabel}</small>
          </div>
        )}
      </div>
      {(r.role || r.index !== null) && (
        <p className="scout-role">
          {r.role && <strong>{r.role}</strong>}
          {r.second_role && <span> · puis {r.second_role}</span>}
          {r.index !== null && (
            <span
              className="scout-index"
              title="Indice FootIQ : moyenne pondérée des centiles sur les stats clés du poste"
            >
              indice <b>{r.index}</b>
            </span>
          )}
        </p>
      )}
      {facts.length > 0 && <p className="scout-facts">{facts.join(' · ')}</p>}
      <ul className="scout-qualities">
        {r.qualities.map((q) => (
          <li key={q.key}>
            <span>{q.label}</span>
            <span className="scout-bar" aria-hidden="true">
              <span style={{ width: `${q.pct}%` }} />
            </span>
            <b>{q.pct}</b>
          </li>
        ))}
      </ul>
      {r.similarity !== null && (
        <p className="scout-why">
          Façon de jouer {r.similarity_parts.roles ?? '—'} % · zones{' '}
          {r.similarity_parts.zones ?? '—'} %
        </p>
      )}
      <p className="scout-minutes">
        {r.minutes.toLocaleString('fr-FR')} min · {r.matches} matchs ·{' '}
        {r.playing_time_pct} % du temps de jeu
      </p>
      <div className="scout-actions">
        <button type="button" onClick={() => onOpen('player', r.id)}>
          Portrait
        </button>
        <button
          type="button"
          onClick={onReference}
          title="Chercher des joueurs au profil proche"
        >
          Profils proches
        </button>
        <button
          type="button"
          className={`scout-pin ${pinned ? 'is-on' : ''}`}
          aria-pressed={pinned}
          aria-label={pinned ? `Retirer ${r.name} de ma liste` : `Suivre ${r.name}`}
          title={pinned ? 'Retirer de ma liste' : 'Ajouter à ma liste de suivi'}
          onClick={() => watch.toggle(r.id)}
        >
          <StarIcon filled={pinned} />
        </button>
      </div>
    </li>
  )
}

export function ScoutingPage({ onOpen }: { onOpen: OpenPortrait }) {
  const { data: options } = useApi<ScoutOptions>(urls.scoutOptions)
  const { data: index } = useApi<ScoutIndexPlayer[]>(urls.scoutPlayers)
  const [f, setF] = useState<Filters>(EMPTY)
  // filtres repliés par défaut sur téléphone
  const [showFilters, setShowFilters] = useState(() => window.innerWidth > 760)
  const set = (patch: Partial<Filters>) => setF((all) => ({ ...all, ...patch }))

  const query = useDebounced(queryOf(f), 350)
  const { data: fresh, error, loading, reload } = useApi<ScoutResponse>(urls.scout(query))
  // les résultats précédents restent affichés pendant la nouvelle recherche
  const [last, setLast] = useState<ScoutResponse | null>(null)
  if (fresh && fresh !== last) setLast(fresh)
  const data = fresh ?? last

  const entities: ProfileEntity[] = useMemo(
    () =>
      (index ?? []).map((p) => ({
        id: p.id,
        name: p.name,
        detail: `${p.position_detail ?? p.group} · ${p.team ?? ''} · ${tierOf(p.tier).short}`,
        imageUrl: p.image_url,
        fallback: initials(p.name),
        cohort: p.group,
        inCohort: p.in_cohort,
      })),
    [index],
  )
  const byId = useMemo(() => new Map((index ?? []).map((p) => [p.id, p])), [index])

  const groups = options?.groups ?? []
  const allowedGroups = f.ref
    ? groups.filter((g) => CATEGORY[g.key] === CATEGORY[f.ref!.group])
    : groups
  const group = groups.find((g) => g.key === f.group)
  const leagueChoices = (options?.tiers ?? [])
    .filter((t) => !f.tiers.length || f.tiers.includes(t.key))
    .flatMap((t) => t.leagues)

  function chooseReference(player: ScoutIndexPlayer | undefined) {
    if (!player) return
    // le poste suit la référence ; rôle et qualités du poste précédent n'ont plus de sens
    setF((all) => ({
      ...all,
      ref: player,
      group: player.group,
      role: all.group === player.group ? all.role : '',
      qualities: all.group === player.group ? all.qualities : {},
    }))
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function chooseGroup(key: string) {
    set({ group: key, role: '', qualities: {} })
  }

  const active =
    Number(!!f.role) +
    Object.keys(f.qualities).length +
    Number(f.tiers.length > 0) +
    Number(f.leagues.length > 0) +
    [f.ageMin, f.ageMax, f.valueMin, f.valueMax, f.contractMax, f.heightMin].filter(
      (v) => v !== null,
    ).length +
    Number(!!f.foot) +
    Number(!!f.nationality) +
    Number(f.minPlaying !== 20)

  return (
    <section className="scout" aria-label="Scouting">
      <div className="scout-start">
        <div className="scout-start-card">
          <h2>À partir d’un joueur</h2>
          <p>
            Des joueurs qui jouent comme lui : mêmes rôles, mêmes zones, à tous les
            niveaux.
          </p>
          {f.ref ? (
            <div className="scout-ref">
              <Crest
                className="ranking-entity-icon ranking-player-icon"
                imageUrl={f.ref.image_url}
                fallback={initials(f.ref.name)}
              />
              <span>
                <strong>{f.ref.name}</strong>
                <small>
                  {f.ref.position_detail} · {f.ref.team} · {tierOf(f.ref.tier).short}
                  {data?.reference?.role && ` · ${data.reference.role}`}
                </small>
              </span>
              <button type="button" onClick={() => set({ ref: null })}>
                Retirer
              </button>
            </div>
          ) : (
            <EntityPicker
              entities={entities}
              label="Joueur de référence"
              placeholder={index ? 'Tape au moins 2 lettres' : 'Chargement des joueurs…'}
              onPick={(entity) => chooseReference(byId.get(entity.id))}
            />
          )}
        </div>
        <div className="scout-start-card">
          <h2>Par profil</h2>
          <p>Choisis un poste, puis le profil de joueur que tu cherches.</p>
          <div className="scout-chips" role="group" aria-label="Poste">
            {allowedGroups.map((g) => (
              <Chip
                key={g.key}
                pressed={f.group === g.key}
                onClick={() => chooseGroup(g.key)}
              >
                {g.label}
              </Chip>
            ))}
          </div>
          {group && group.roles.length > 0 && (
            <>
              <div className="scout-roles" role="group" aria-label="Profil recherché">
                <button
                  type="button"
                  aria-pressed={!f.role}
                  onClick={() => set({ role: '' })}
                >
                  <strong>Tous les profils</strong>
                  <small>{group.label.toLowerCase()}, sans distinction</small>
                </button>
                {group.roles.map((r) => (
                  <button
                    key={r.name}
                    type="button"
                    aria-pressed={f.role === r.name}
                    onClick={() => set({ role: f.role === r.name ? '' : r.name })}
                  >
                    <strong>{r.name}</strong>
                    <small>{r.why}</small>
                  </button>
                ))}
              </div>
              {f.role && (
                <label className="scout-check">
                  <input
                    type="checkbox"
                    checked={f.roleSecondary}
                    onChange={(e) => set({ roleSecondary: e.target.checked })}
                  />
                  Inclure les joueurs dont c’est le profil secondaire
                </label>
              )}
            </>
          )}
        </div>
      </div>

      <div className="scout-layout">
        <aside className="scout-filters" aria-label="Filtres">
          <button
            type="button"
            className="scout-filters-toggle"
            aria-expanded={showFilters}
            onClick={() => setShowFilters((v) => !v)}
          >
            Filtres{active > 0 && <span>{active}</span>}
          </button>
          <div className="scout-filters-body" hidden={!showFilters}>
            {group && (
              <Field label="Qualités (centile minimal)">
                <ul className="scout-quality-list">
                  {group.qualities.map((q) => {
                    const min = f.qualities[q.key]
                    const on = min !== undefined
                    return (
                      <li key={q.key} className={on ? 'on' : ''}>
                        <label>
                          <input
                            type="checkbox"
                            checked={on}
                            onChange={() => {
                              const next = { ...f.qualities }
                              if (on) delete next[q.key]
                              else next[q.key] = 70
                              set({ qualities: next })
                            }}
                          />
                          {q.label}
                        </label>
                        {on && (
                          <select
                            aria-label={`${q.label} : centile minimal`}
                            value={min}
                            onChange={(e) =>
                              set({
                                qualities: {
                                  ...f.qualities,
                                  [q.key]: Number(e.target.value),
                                },
                              })
                            }
                          >
                            {LEVELS.map((level) => (
                              <option key={level} value={level}>
                                ≥ {level}
                              </option>
                            ))}
                          </select>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </Field>
            )}

            <Field label="Niveau">
              <div className="scout-chips">
                {TIERS.map((t) => (
                  <Chip
                    key={t.key}
                    pressed={f.tiers.includes(t.key)}
                    onClick={() => set({ tiers: toggle(f.tiers, t.key), leagues: [] })}
                  >
                    {t.short}
                  </Chip>
                ))}
              </div>
            </Field>

            {leagueChoices.length > 0 && (
              <Field label="Championnats">
                <div className="scout-chips">
                  {leagueChoices.map((league) => (
                    <Chip
                      key={league.key}
                      pressed={f.leagues.includes(league.key)}
                      onClick={() => set({ leagues: toggle(f.leagues, league.key) })}
                    >
                      {league.name}
                    </Chip>
                  ))}
                </div>
              </Field>
            )}

            <div className="scout-pair">
              <Field label="Âge">
                <div className="scout-range">
                  <NumberField
                    label="Âge minimum"
                    placeholder="Min"
                    value={f.ageMin}
                    onChange={(v) => set({ ageMin: v })}
                  />
                  <NumberField
                    label="Âge maximum"
                    placeholder="Max"
                    value={f.ageMax}
                    onChange={(v) => set({ ageMax: v })}
                  />
                </div>
              </Field>
              <Field label="Valeur (M€)">
                <div className="scout-range">
                  <NumberField
                    label="Valeur minimale en millions d’euros"
                    placeholder="Min"
                    step={0.5}
                    value={f.valueMin}
                    onChange={(v) => set({ valueMin: v })}
                  />
                  <NumberField
                    label="Valeur maximale en millions d’euros"
                    placeholder="Max"
                    step={0.5}
                    value={f.valueMax}
                    onChange={(v) => set({ valueMax: v })}
                  />
                </div>
              </Field>
            </div>

            <div className="scout-pair">
              <Field label="Fin de contrat">
                <select
                  value={f.contractMax ?? ''}
                  onChange={(e) =>
                    set({ contractMax: e.target.value ? Number(e.target.value) : null })
                  }
                >
                  <option value="">Peu importe</option>
                  {CONTRACT_YEARS.map((year) => (
                    <option key={year} value={year}>
                      {year} au plus tard
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Pied fort">
                <select
                  value={f.foot}
                  onChange={(e) => set({ foot: e.target.value as Filters['foot'] })}
                >
                  <option value="">Peu importe</option>
                  {Object.entries(FEET).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>

            <div className="scout-pair">
              <Field label="Taille minimale (cm)">
                <NumberField
                  label="Taille minimale en centimètres"
                  placeholder="ex. 185"
                  value={f.heightMin}
                  onChange={(v) => set({ heightMin: v })}
                />
              </Field>
              <Field label="Temps de jeu">
                <select
                  value={f.minPlaying}
                  onChange={(e) => set({ minPlaying: Number(e.target.value) })}
                >
                  <option value={20}>Au moins 20 %</option>
                  <option value={40}>Au moins 40 %</option>
                  <option value={60}>Titulaire (60 % et plus)</option>
                </select>
              </Field>
            </div>

            <Field label="Nationalité">
              <select
                value={f.nationality}
                onChange={(e) => set({ nationality: e.target.value })}
              >
                <option value="">Toutes</option>
                {(options?.nationalities ?? [])
                  .map((n) => [n, countryName(n)] as const)
                  .sort((a, b) => a[1].localeCompare(b[1], 'fr'))
                  .map(([n, label]) => (
                    <option key={n} value={n}>
                      {label}
                    </option>
                  ))}
              </select>
            </Field>

            {active > 0 && (
              <button
                type="button"
                className="scout-reset"
                onClick={() => setF({ ...EMPTY, ref: f.ref, group: f.group })}
              >
                Effacer les filtres
              </button>
            )}
          </div>
        </aside>

        <div className="scout-results">
          <div className="scout-results-head">
            <p aria-live="polite">
              {data
                ? data.total === 0
                  ? 'Aucun joueur ne correspond'
                  : `${data.total.toLocaleString('fr-FR')} joueur${data.total > 1 ? 's' : ''} correspond${data.total > 1 ? 'ent' : ''}${data.total > data.results.length ? `, ${data.results.length} affichés` : ''}`
                : 'Recherche…'}
            </p>
            <label className="scout-sort">
              Trier par
              <select
                value={f.sort}
                onChange={(e) => set({ sort: e.target.value as Sort })}
              >
                {SORTS.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="scout-hint">
            Centiles calculés dans le niveau de chaque joueur (top 5, tremplins ou D2).
            Les joueurs sans valeur, âge ou contrat connus sont écartés quand ce filtre
            est utilisé.
          </p>
          {error ? (
            <div className="message-panel error-panel" role="alert">
              <div className="message-icon">!</div>
              <div>
                <h2>Recherche indisponible</h2>
                <p>{error}</p>
                <button className="retry-button" onClick={reload}>
                  Réessayer
                </button>
              </div>
            </div>
          ) : loading && !data ? (
            <div className="portrait-loading" aria-live="polite">
              <span className="loader" />
              <p>Recherche en cours…</p>
            </div>
          ) : data && data.results.length === 0 ? (
            <p className="scout-empty">
              Aucun joueur avec ces critères. Baisse un centile minimal ou retire un
              filtre.
            </p>
          ) : (
            <ul className={`scout-list ${loading ? 'is-loading' : ''}`}>
              {data?.results.map((r) => (
                <ResultCard
                  key={r.id}
                  r={r}
                  hasReference={!!f.ref}
                  onOpen={onOpen}
                  onReference={() => chooseReference(byId.get(r.id))}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  )
}
