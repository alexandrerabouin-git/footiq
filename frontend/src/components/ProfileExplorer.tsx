import { useEffect, useId, useMemo, useState, type ReactNode } from 'react'
import { percentileColor } from '../format'
import { PizzaChart, type PizzaSeries } from './PizzaChart'
import { Crest } from './ui'

export type ProfileEntity = {
  id: string
  name: string
  detail: string
  imageUrl: string | null
  fallback: string
  /** Groupe de comparaison (poste pour un joueur). */
  cohort: string
  /** Compte dans le calcul des centiles. */
  inCohort: boolean
}

export type ProfileAxis = {
  key: string
  label: string
  lowerIsBetter?: boolean
  format: (value: number) => string
}

const COMPARE_COLORS = ['#2fd07a', '#ff8fd0', '#f2cf4a']
const MAX_COMPARED = COMPARE_COLORS.length

/** Part du groupe faisant moins bien, de 0 à 100. */
function percentile(value: number, sample: number[], lowerIsBetter?: boolean) {
  if (sample.length === 0) return null
  let below = 0
  let equal = 0
  for (const item of sample) {
    if (item === value) equal += 1
    else if (lowerIsBetter ? item > value : item < value) below += 1
  }
  return Math.round(((below + equal / 2) / sample.length) * 100)
}

const sameCohort = (cohort: string, mainCohort: string) => cohort === mainCohort

/** Minuscules sans accents, pour chercher « mbappe » comme « Mbappé ». */
function fold(text: string) {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('fr')
}

export function EntityPicker({
  entities,
  label,
  placeholder,
  onPick,
}: {
  entities: ProfileEntity[]
  label: string
  placeholder: string
  onPick: (entity: ProfileEntity) => void
}) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const listId = useId()
  const search = fold(query.trim())
  const matches = useMemo(() => {
    if (search.length < 2) return []
    return entities
      .flatMap((entity) => {
        const name = fold(entity.name)
        const score =
          name === search
            ? 0
            : name.startsWith(search)
              ? 1
              : name.split(/[\s-]/).some((word) => word.startsWith(search))
                ? 2
                : name.includes(search)
                  ? 3
                  : fold(entity.detail).includes(search)
                    ? 4
                    : 9
        return score < 9 ? [{ entity, score }] : []
      })
      .sort((a, b) => a.score - b.score)
      .slice(0, 8)
      .map(({ entity }) => entity)
  }, [entities, search])
  const shown = open && search.length >= 2

  function pick(entity: ProfileEntity) {
    onPick(entity)
    setQuery('')
    setOpen(false)
  }

  /** Met en valeur la partie qui correspond à la recherche. */
  function highlight(name: string) {
    const start = fold(name).indexOf(search)
    if (start < 0) return name
    return (
      <>
        {name.slice(0, start)}
        <mark>{name.slice(start, start + search.length)}</mark>
        {name.slice(start + search.length)}
      </>
    )
  }

  return (
    <div className="club-ranking-control profile-picker">
      <span>{label}</span>
      <div className="picker">
        <label className="search-box">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="10.8" cy="10.8" r="6.8" />
            <path d="m16 16 4.5 4.5" />
          </svg>
          <input
            role="combobox"
            aria-label={label}
            aria-expanded={shown}
            aria-controls={listId}
            aria-activedescendant={
              shown && matches[active] ? `${listId}-${active}` : undefined
            }
            autoComplete="off"
            type="search"
            value={query}
            placeholder={placeholder}
            onFocus={() => setOpen(true)}
            onBlur={() => setOpen(false)}
            onChange={(event) => {
              setQuery(event.target.value)
              setActive(0)
              setOpen(true)
            }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown') {
                event.preventDefault()
                setActive((index) => Math.min(index + 1, matches.length - 1))
              } else if (event.key === 'ArrowUp') {
                event.preventDefault()
                setActive((index) => Math.max(index - 1, 0))
              } else if (event.key === 'Enter' && matches[active]) {
                pick(matches[active])
              } else if (event.key === 'Escape') {
                setOpen(false)
              }
            }}
          />
          {query && (
            <button
              type="button"
              className="picker-clear"
              aria-label="Effacer la recherche"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => setQuery('')}
            >
              ×
            </button>
          )}
        </label>
        {shown && (
          <ul className="picker-list" id={listId} role="listbox" aria-label={label}>
            {matches.length === 0 ? (
              <li className="picker-empty">Aucun résultat pour « {query.trim()} »</li>
            ) : (
              matches.map((entity, index) => (
                <li
                  key={entity.id}
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={index === active}
                  onMouseEnter={() => setActive(index)}
                  onMouseDown={(event) => {
                    event.preventDefault()
                    pick(entity)
                  }}
                >
                  <Crest
                    className="ranking-entity-icon ranking-player-icon"
                    imageUrl={entity.imageUrl}
                    fallback={entity.fallback}
                  />
                  <span>
                    <strong>{highlight(entity.name)}</strong>
                    <small>{entity.detail}</small>
                  </span>
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </div>
  )
}

export function ProfileExplorer({
  entities,
  initialId,
  axesFor,
  valueOf,
  cohortText,
  inSample = sameCohort,
  percentileOf,
  noun,
  toolbar,
  focus,
  request,
  onSelection,
  comparePlaceholder,
}: {
  entities: ProfileEntity[]
  initialId: string | undefined
  axesFor: (cohort: string) => ProfileAxis[]
  valueOf: (entityId: string, axisKey: string) => number | null
  cohortText: (cohort: string, size: number) => string
  /** Le groupe `cohort` sert-il de référence pour noter une entité du groupe `mainCohort` ? */
  inSample?: (cohort: string, mainCohort: string) => boolean
  /** Centiles fournis par le backend (sinon calculés ici sur le groupe). */
  percentileOf?: (entityId: string, axisKey: string) => number | null
  noun: { one: string; search: string }
  toolbar?: ReactNode
  /** Entité à afficher, demandée depuis une autre vue. */
  focus?: { id: string; nonce: number }
  /** Sélection complète demandée (lien partagé, liste de suivi) : référence puis comparés. */
  request?: { ids: string[]; nonce: number }
  /** Sélection affichée, pour l'inscrire dans l'adresse (vide tant que rien n'est choisi). */
  onSelection?: (ids: string[]) => void
  /** Donné : on ne compare qu'au sein du groupe de la référence (même poste) ; texte du
   *  champ « Comparer avec » pour ce groupe. */
  comparePlaceholder?: (cohort: string) => string
}) {
  const [mainId, setMainId] = useState<string | undefined>(request?.ids[0])
  const [comparedIds, setComparedIds] = useState<string[]>(request?.ids.slice(1) ?? [])
  const [seenFocus, setSeenFocus] = useState(focus)
  const [seenRequest, setSeenRequest] = useState(request)
  if (focus !== seenFocus) {
    setSeenFocus(focus)
    if (focus) {
      setMainId(focus.id)
      setComparedIds([])
    }
  }
  if (request !== seenRequest) {
    setSeenRequest(request)
    if (request) {
      setMainId(request.ids[0])
      setComparedIds(request.ids.slice(1))
    }
  }
  const byId = useMemo(
    () => new Map(entities.map((entity) => [entity.id, entity])),
    [entities],
  )
  const main = byId.get(mainId ?? '') ?? byId.get(initialId ?? '') ?? entities[0]
  const sameGroupOnly = !!comparePlaceholder
  const comparable = (entity: ProfileEntity) =>
    !!main && entity.id !== main.id && (!sameGroupOnly || entity.cohort === main.cohort)
  // un joueur d'un autre poste (lien ancien, référence changée) sort de la comparaison
  const compared = comparedIds
    .map((id) => byId.get(id))
    .filter((entity): entity is ProfileEntity => !!entity && comparable(entity))

  // La sélection s'écrit dans l'adresse : un lien envoyé rouvre la même comparaison.
  const selection =
    main && (mainId || compared.length) ? [main.id, ...compared.map((e) => e.id)] : []
  const selectionKey = selection.join(',')
  useEffect(() => {
    onSelection?.(selectionKey ? selectionKey.split(',') : [])
  }, [selectionKey, onSelection])

  const axes = useMemo(() => (main ? axesFor(main.cohort) : []), [axesFor, main])
  const cohort = useMemo(
    () =>
      entities.filter(
        (entity) => entity.inCohort && !!main && inSample(entity.cohort, main.cohort),
      ),
    [entities, main, inSample],
  )
  const samples = useMemo(
    () =>
      axes.map((axis) =>
        cohort.flatMap((entity) => {
          const value = valueOf(entity.id, axis.key)
          return value === null ? [] : [value]
        }),
      ),
    [axes, cohort, valueOf],
  )

  if (!main) return null
  const shown = [main, ...compared]
  const rows = shown.map((entity) =>
    axes.map((axis, index) => {
      const value = valueOf(entity.id, axis.key)
      return {
        value,
        percentile: percentileOf
          ? percentileOf(entity.id, axis.key)
          : value === null
            ? null
            : percentile(value, samples[index], axis.lowerIsBetter),
      }
    }),
  )
  const series: PizzaSeries[] = shown.map((entity, index) => ({
    id: entity.id,
    name: entity.name,
    color: index === 0 ? '#5b8cff' : COMPARE_COLORS[index - 1],
    values: rows[index].map((row) => row.percentile),
  }))

  return (
    <section
      className="club-ranking-panel profile-panel"
      aria-label={`Profil ${noun.one}`}
    >
      <div className="club-ranking-toolbar">
        {toolbar}
        <EntityPicker
          entities={entities}
          label={`Rechercher ${noun.search}`}
          placeholder="Tape au moins 2 lettres"
          onPick={(entity) => {
            setMainId(entity.id)
            setComparedIds((ids) => ids.filter((id) => id !== entity.id))
          }}
        />
        {compared.length < MAX_COMPARED && (
          <EntityPicker
            entities={entities.filter(comparable)}
            label="Comparer avec"
            placeholder={comparePlaceholder?.(main.cohort) ?? `Ajouter ${noun.search}`}
            onPick={(entity) =>
              setComparedIds((ids) =>
                ids.includes(entity.id) ? ids : [...ids, entity.id].slice(-MAX_COMPARED),
              )
            }
          />
        )}
      </div>

      <div className="profile-legend">
        {shown.map((entity, index) => (
          <div
            key={entity.id}
            className={`profile-chip ${index === 0 ? 'main' : ''}`}
            style={{ borderColor: series[index].color }}
          >
            <Crest
              className="ranking-entity-icon ranking-player-icon"
              imageUrl={entity.imageUrl}
              fallback={entity.fallback}
            />
            <span>
              <strong>{entity.name}</strong>
              <small>{entity.detail}</small>
            </span>
            {index > 0 && (
              <button
                type="button"
                aria-label={`Retirer ${entity.name} de la comparaison`}
                onClick={() =>
                  setComparedIds((ids) => ids.filter((id) => id !== entity.id))
                }
              >
                ×
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="profile-body">
        <figure className="profile-figure">
          <PizzaChart axes={axes.map((axis) => axis.label)} series={series} />
          <figcaption>{cohortText(main.cohort, cohort.length)}</figcaption>
        </figure>

        <div className="club-ranking-table-wrap profile-table-wrap">
          <table className="club-ranking-table profile-table">
            <thead>
              <tr>
                <th scope="col">Stat</th>
                {shown.map((entity, index) => (
                  <th key={entity.id} scope="col">
                    <span
                      className="profile-swatch"
                      style={{ background: series[index].color }}
                    />
                    {entity.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {axes.map((axis, axisIndex) => (
                <tr key={axis.key}>
                  <th scope="row">{axis.label}</th>
                  {rows.map((row, index) => {
                    const { value, percentile: rank } = row[axisIndex]
                    return (
                      <td key={shown[index].id}>
                        {value === null ? (
                          '—'
                        ) : (
                          <span className="profile-cell">
                            {axis.format(value)}
                            {rank !== null && (
                              <b style={{ background: percentileColor(rank) }}>{rank}</b>
                            )}
                          </span>
                        )}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
