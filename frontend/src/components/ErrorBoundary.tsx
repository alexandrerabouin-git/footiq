import { Component, type ErrorInfo, type ReactNode } from 'react'

type Props = {
  children: ReactNode
  /** Toute l'application : propose de recharger la page plutôt que de réessayer. */
  global?: boolean
  /** Change quand on change de page : l'erreur est oubliée et la page réessaie. */
  resetKey?: string
}

type State = { error: Error | null; resetKey?: string }

/**
 * Filet de sécurité : si un composant plante (donnée inattendue…), on affiche un message
 * au lieu d'une page blanche. Le reste du site continue de fonctionner.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, resetKey: this.props.resetKey }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error }
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey !== state.resetKey
      ? { error: null, resetKey: props.resetKey }
      : null
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('FootIQ : erreur d’affichage', error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    const { global } = this.props
    return (
      <section className={`crash-panel ${global ? 'is-global' : ''}`} role="alert">
        <div className="crash-icon" aria-hidden="true">
          !
        </div>
        <h2>Un problème est survenu</h2>
        <p>
          {global
            ? 'L’affichage a rencontré une erreur inattendue. Recharge la page pour repartir.'
            : 'Cette partie de la page n’a pas pu s’afficher. Le reste du site fonctionne : tu peux réessayer ou changer d’onglet.'}
        </p>
        <div className="crash-actions">
          {!global && (
            <button type="button" onClick={() => this.setState({ error: null })}>
              Réessayer
            </button>
          )}
          <button
            type="button"
            className={global ? '' : 'is-secondary'}
            onClick={() => window.location.reload()}
          >
            Recharger la page
          </button>
        </div>
      </section>
    )
  }
}
