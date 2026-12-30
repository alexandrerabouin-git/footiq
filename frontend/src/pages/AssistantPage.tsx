import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { preload } from '../api'
import { demoHeaders } from '../demo'
import type { OpenPortrait } from '../components/Portrait'
import { ClubReport, PlayerReport } from '../components/Report'
import { Crest } from '../components/ui'

type Link = {
  kind: 'player' | 'club'
  id: string
  name: string
  detail: string | null
  image_url: string | null
}

type Reply = {
  content: string
  links: Link[]
  steps: string[]
  model?: string
  seconds?: number
  reports: { kind: 'player' | 'club'; id: string; compare: string | null }[]
  /** Réponse reprise du cache du serveur (question déjà posée récemment). */
  cached?: boolean
}

/** Ancien historique des conversations, gardé par les versions précédentes : effacé. */
const OLD_HISTORY_KEY = 'footiq-assistant'

const SUGGESTIONS = [
  'Trouve-moi un ailier dribbleur de moins de 21 ans en D2, à moins de 2 M€',
  'Qui joue comme Vitinha dans les ligues tremplins ?',
  'Rapport avec graphiques sur Lens comparé à Lille',
  'Fais-moi un rapport avec graphiques sur Bakwa',
]

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Motif d'un nom tolérant aux espaces insécables et tirets typographiques du modèle. */
const namePattern = (name: string) =>
  escape(name).replace(/\s+/g, '[\\s\\u00a0\\u202f]+').replace(/-/g, '[-\\u2010\\u2011]')

/** Texte en ligne : **gras**, *italique*, et noms cités rendus cliquables. */
function Inline({
  text,
  links,
  onOpen,
}: {
  text: string
  links: Link[]
  onOpen: OpenPortrait
}) {
  const named = [...links].sort((a, b) => b.name.length - a.name.length)
  const parts: ReactNode[] = []
  const pattern = new RegExp(
    [
      '\\*\\*(.+?)\\*\\*',
      '\\*([^*\\s][^*]*?)\\*',
      ...(named.length ? [`(${named.map((l) => namePattern(l.name)).join('|')})`] : []),
    ].join('|'),
    'g',
  )
  const findLink = (value: string) =>
    named.find((l) => new RegExp(`^${namePattern(l.name)}$`).test(value))

  const renderPlain = (value: string, key: string): ReactNode => {
    const link = findLink(value)
    return link ? (
      <button
        key={key}
        type="button"
        className="assistant-name"
        {...preload(link.kind, link.id)}
        onClick={() => onOpen(link.kind, link.id)}
      >
        {value}
      </button>
    ) : (
      <Fragment key={key}>{value}</Fragment>
    )
  }

  let last = 0
  for (const match of text.matchAll(pattern)) {
    const at = match.index ?? 0
    if (at > last) parts.push(text.slice(last, at))
    const key = `${at}`
    if (match[1] !== undefined) {
      const link = findLink(match[1])
      parts.push(
        <strong key={key}>{link ? renderPlain(match[1], key) : match[1]}</strong>,
      )
    } else if (match[2] !== undefined) {
      parts.push(<em key={key}>{match[2]}</em>)
    } else {
      parts.push(renderPlain(match[0], key))
    }
    last = at + match[0].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return <>{parts}</>
}

/** Rendu léger du Markdown renvoyé par le modèle : titres, listes, paragraphes. */
function Answer({
  text,
  links,
  onOpen,
}: {
  text: string
  links: Link[]
  onOpen: OpenPortrait
}) {
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; items: { depth: number; text: string }[] } | null = null
  let paragraph: string[] = []
  const inline = (value: string) => <Inline text={value} links={links} onOpen={onOpen} />

  const flush = () => {
    if (paragraph.length) {
      const lines = paragraph
      blocks.push(
        <p key={blocks.length}>
          {lines.map((line, i) => (
            <Fragment key={i}>
              {i > 0 && <br />}
              {inline(line)}
            </Fragment>
          ))}
        </p>,
      )
      paragraph = []
    }
    if (list) {
      const { ordered, items } = list
      const Tag = ordered ? 'ol' : 'ul'
      blocks.push(
        <Tag key={blocks.length}>
          {items.map((item, i) => (
            <li key={i} className={item.depth ? 'is-nested' : undefined}>
              {inline(item.text)}
            </li>
          ))}
        </Tag>,
      )
      list = null
    }
  }

  for (const raw of text.split('\n')) {
    const line = raw.trimEnd()
    const bullet = /^(\s*)(?:[-*•]|(\d+)[.)])\s+(.*)$/.exec(line)
    if (!line.trim() || /^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      flush()
    } else if (/^\s*\|?\s*:?-{3,}/.test(line)) {
      continue // séparateur de tableau
    } else if (line.trim().startsWith('#')) {
      flush()
      blocks.push(<h3 key={blocks.length}>{inline(line.replace(/^\s*#+\s*/, ''))}</h3>)
    } else if (bullet) {
      if (paragraph.length) flush()
      const ordered = bullet[2] !== undefined
      if (!list || (list.ordered !== ordered && bullet[1].length === 0)) {
        flush()
        list = { ordered, items: [] }
      }
      list.items.push({ depth: bullet[1].length >= 2 ? 1 : 0, text: bullet[3] })
    } else if (line.trim().startsWith('|')) {
      flush()
      const cells = line
        .split('|')
        .map((c) => c.trim())
        .filter(Boolean)
      blocks.push(<p key={blocks.length}>{inline(cells.join(' · '))}</p>)
    } else {
      if (list) flush()
      paragraph.push(line.trim())
    }
  }
  flush()
  return <div className="assistant-answer">{blocks}</div>
}

/** Ce que l'assistant sait faire et ses limites, à côté du chat. */
function AssistantAside() {
  return (
    <aside className="assistant-aside" aria-label="À propos de l'assistant">
      <section>
        <h2>Ce qu’il sait faire</h2>
        <ul>
          <li>
            <strong>Rapports avec graphiques</strong> sur un joueur ou un club, seul ou
            comparé
          </li>
          <li>
            <strong>Recherche de profils</strong> par poste, rôle, âge, valeur ou contrat
          </li>
          <li>
            <strong>Joueurs similaires</strong> : « qui joue comme… » à tous les niveaux
          </li>
          <li>
            <strong>Classements</strong> sur n’importe quelle statistique
          </li>
        </ul>
      </section>
      <section>
        <h2>Bon à savoir</h2>
        <ul>
          <li>Il répond uniquement à partir des données FootIQ de la saison en cours.</li>
          <li>
            Chaque question est traitée seule : il ne garde pas le fil d’une question à
            l’autre.
          </li>
          <li>Clique sur un nom dans la réponse pour ouvrir sa fiche.</li>
        </ul>
      </section>
    </aside>
  )
}

export function AssistantPage({
  onOpen,
  question,
}: {
  onOpen: OpenPortrait
  /** Question envoyée depuis une autre page (bouton « Rapport IA », accueil). */
  question?: { text: string; nonce: number }
}) {
  // Une question, une réponse : aucun contexte n'est gardé d'une question à l'autre.
  const [asked, setAsked] = useState<string | null>(null)
  const [reply, setReply] = useState<Reply | null>(null)
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Questions restantes aujourd'hui (null : pas de limite, ex. clé de démo ou en local).
  const [remaining, setRemaining] = useState<number | null>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    fetch('/api/assistant/status', { headers: demoHeaders() })
      .then((response) => (response.ok ? response.json() : null))
      .then((payload) => setRemaining(payload?.remaining ?? null))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    try {
      localStorage.removeItem(OLD_HISTORY_KEY)
    } catch {
      // stockage indisponible : rien à effacer
    }
  }, [])

  const handled = useRef(question?.nonce)
  useEffect(() => {
    if (!question || question.nonce === handled.current) return
    handled.current = question.nonce
    const { text } = question
    // Une réponse en cours : la question attend dans le champ de saisie.
    queueMicrotask(() => (pending ? setDraft(text) : void send(text)))
    // send et pending sont lus au moment où la question arrive, pas suivis
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [question])

  function reset() {
    setAsked(null)
    setReply(null)
    setError(null)
    setDraft('')
    window.scrollTo({ top: 0, behavior: 'smooth' })
    queueMicrotask(() => inputRef.current?.focus())
  }

  /** `fresh` : ignorer le cache du serveur (bouton « Relancer »). */
  async function send(text: string, fresh = false) {
    const asking = text.trim()
    if (!asking || pending) return
    setAsked(asking)
    setReply(null)
    setDraft('')
    setError(null)
    setPending(true)
    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...demoHeaders() },
        body: JSON.stringify({ question: asking, fresh }),
      })
      const payload = await response.json().catch(() => null)
      if (response.status === 429) setRemaining(0)
      if (!response.ok) {
        throw new Error(
          typeof payload?.detail === 'string'
            ? payload.detail
            : `L'assistant n'a pas pu répondre (${response.status}).`,
        )
      }
      setReply({
        content: payload.answer,
        links: payload.links ?? [],
        steps: payload.steps ?? [],
        model: payload.model,
        seconds: payload.seconds,
        reports: payload.reports ?? [],
        cached: payload.cached,
      })
      if (typeof payload.remaining === 'number') setRemaining(payload.remaining)
    } catch (err) {
      setError(err instanceof Error ? err.message : "L'assistant n'a pas pu répondre.")
      setAsked(null)
      setDraft(asking)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="assistant-layout">
      <div className="assistant">
        {!asked ? (
          <>
            <section className="assistant-empty">
              <h2>Pose une question de scouting</h2>
              <p>
                L’assistant cherche dans les données FootIQ (joueurs, clubs, rôles,
                centiles, valeurs) et cite ses chiffres. Chaque question est traitée seule
                : pour en poser une autre, tu repars d’une page vierge.
              </p>
              <div className="assistant-suggestions">
                {SUGGESTIONS.map((suggestion) => (
                  <button key={suggestion} type="button" onClick={() => send(suggestion)}>
                    {suggestion}
                  </button>
                ))}
              </div>
            </section>
            {error && (
              <p className="assistant-error" role="alert">
                {error}
              </p>
            )}
            <form
              className="assistant-composer"
              onSubmit={(event) => {
                event.preventDefault()
                send(draft)
              }}
            >
              <textarea
                ref={inputRef}
                value={draft}
                rows={1}
                maxLength={1500}
                placeholder="Ex. : un milieu relanceur de moins de 23 ans en Eredivisie"
                aria-label="Question pour l'assistant"
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    send(draft)
                  }
                }}
              />
              <button type="submit" disabled={pending || !draft.trim()}>
                Envoyer
              </button>
            </form>
            {remaining !== null && (
              <p className={`assistant-quota ${remaining === 0 ? 'is-spent' : ''}`}>
                {remaining > 0
                  ? `Une question offerte par jour : il te reste ${remaining} question aujourd’hui. Les exemples déjà posés par d’autres visiteurs ne comptent pas.`
                  : 'Question du jour utilisée : reviens demain pour une nouvelle question. Les exemples déjà posés restent consultables.'}
              </p>
            )}
          </>
        ) : (
          <div className="assistant-thread" aria-live="polite">
            <div className="assistant-msg is-user">
              <p>{asked}</p>
            </div>
            {pending || !reply ? (
              <div className="assistant-msg is-bot is-pending">
                <span className="loader" />
                <p>Je consulte les données FootIQ…</p>
              </div>
            ) : (
              <div className="assistant-msg is-bot">
                <Answer text={reply.content} links={reply.links} onOpen={onOpen} />
                {reply.reports.map((report) => {
                  const Report = report.kind === 'club' ? ClubReport : PlayerReport
                  return (
                    <Report
                      key={`${report.kind}-${report.id}-${report.compare}`}
                      id={report.id}
                      compareId={report.compare}
                      onOpen={onOpen}
                    />
                  )
                })}
                {reply.links.length > 0 && (
                  <div className="assistant-links">
                    {reply.links.map((link) => (
                      <button
                        key={link.id}
                        type="button"
                        {...preload(link.kind, link.id)}
                        onClick={() => onOpen(link.kind, link.id)}
                      >
                        <Crest
                          className={`assistant-crest ${link.kind}`}
                          imageUrl={link.image_url}
                          fallback={link.name.slice(0, 1)}
                        />
                        <span>
                          <strong>{link.name}</strong>
                          {link.detail && <small>{link.detail}</small>}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
                {reply.steps.length > 0 && (
                  <details className="assistant-steps">
                    <summary>
                      {reply.steps.length} étape{reply.steps.length > 1 ? 's' : ''} ·{' '}
                      {reply.cached ? 'réponse déjà calculée' : `${reply.seconds} s`}
                    </summary>
                    <ol>
                      {reply.steps.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                    <small>{reply.model}</small>
                  </details>
                )}
              </div>
            )}
            <div className="assistant-next">
              <button
                type="button"
                className="assistant-new"
                disabled={pending}
                onClick={reset}
              >
                Nouvelle question
              </button>
              {reply && (
                <button
                  type="button"
                  className="assistant-retry"
                  disabled={pending}
                  title="Reposer la même question sans réutiliser une réponse déjà calculée"
                  onClick={() => send(asked, true)}
                >
                  Relancer
                </button>
              )}
            </div>
          </div>
        )}
      </div>
      <AssistantAside />
    </div>
  )
}
