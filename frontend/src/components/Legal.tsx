import { SEASON } from '../api'
import { TIERS } from '../tiers'

/**
 * Éditeur du site : à compléter avant la mise en ligne (obligatoire pour un site public
 * en France, loi pour la confiance dans l'économie numérique, article 6).
 */
const EDITOR = {
  name: 'Alexandre Rabouin',
  contact: 'alexandre.rbn4@gmail.com',
}

/** Hébergeur : à mettre à jour si le serveur change. */
const HOST = {
  name: 'Oracle Corporation (Oracle Cloud Infrastructure)',
  address: '2300 Oracle Way, Austin, TX 78741, États-Unis',
  site: 'oracle.com',
}

const SECTIONS = [
  { id: 'editeur', label: 'Éditeur' },
  { id: 'hebergement', label: 'Hébergement' },
  { id: 'sources', label: 'Sources des données' },
  { id: 'methode', label: 'Méthode' },
  { id: 'assistant', label: 'Assistant IA' },
  { id: 'donnees', label: 'Données personnelles' },
  { id: 'propriete', label: 'Propriété intellectuelle' },
]

/** Mentions légales, sources des données et méthode de calcul. */
export function LegalPage() {
  return (
    <article className="legal-page" aria-labelledby="legal-title">
      <header className="legal-head">
        <p className="section-kicker">Informations</p>
        <h1 id="legal-title">Mentions légales et sources</h1>
        <p className="heading-copy">
          Qui édite FootIQ, d’où viennent les données et comment les chiffres sont
          calculés.
        </p>
      </header>

      <div className="legal-layout">
        <nav className="legal-toc" aria-label="Sommaire">
          <p>Sommaire</p>
          <ol>
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a href={`#${section.id}`}>{section.label}</a>
              </li>
            ))}
          </ol>
        </nav>

        <div className="legal-body">
          <section id="editeur">
            <h2>Éditeur</h2>
            <p>
              FootIQ est un projet personnel, non commercial, réalisé dans le cadre d’un
              portfolio. Il est édité par <strong>{EDITOR.name}</strong>, joignable à{' '}
              <a href={`mailto:${EDITOR.contact}`}>{EDITOR.contact}</a>, qui en est aussi
              le directeur de la publication.
            </p>
          </section>

          <section id="hebergement">
            <h2>Hébergement</h2>
            <p>
              Le site est hébergé par <strong>{HOST.name}</strong>, {HOST.address} (
              {HOST.site}).
            </p>
          </section>

          <section id="sources">
            <h2>Sources des données</h2>
            <ul>
              <li>
                <strong>Statistiques de match</strong> (événements, tirs, passes, zones
                d’action, compositions) : PitchAPI.
              </li>
              <li>
                <strong>Profils des joueurs</strong> (âge, taille, pied, nationalité,
                contrat, valeur marchande) : Bzzoiro Sports Data. Ces données servent aux
                calculs et ne sont pas redistribuées telles quelles.
              </li>
            </ul>
            <p>Compétitions couvertes pour la saison {SEASON} :</p>
            <ul className="legal-tiers">
              {TIERS.map((tier) => (
                <li key={tier.key}>
                  <strong>{tier.label}</strong> : {tier.leagues}
                </li>
              ))}
            </ul>
            <p>
              Les données sont mises à jour chaque semaine. Elles peuvent contenir des
              erreurs ou des retards par rapport aux matchs réels.
            </p>
          </section>

          <section id="methode">
            <h2>Méthode</h2>
            <ul>
              <li>
                Les stats des joueurs sont ramenées à 90 minutes, celles des clubs à un
                match.
              </li>
              <li>
                Un <strong>centile</strong> situe un joueur parmi ceux du même poste et du
                même niveau : 80 signifie qu’il fait mieux que 80 % d’entre eux.
              </li>
              <li>
                La référence ne retient que les joueurs ayant disputé au moins 20 % des
                minutes de leur club. Les autres sont situés par rapport à elle.
              </li>
              <li>
                Les stats défensives sont ajustées à la possession : une équipe qui a
                souvent le ballon laisse moins d’occasions de défendre.
              </li>
              <li>
                Les rôles de jeu et les profils similaires sont déduits de ces centiles et
                des zones occupées. Ce sont des lectures statistiques, pas des jugements
                d’experts.
              </li>
            </ul>
          </section>

          <section id="assistant">
            <h2>Assistant IA</h2>
            <p>
              L’assistant répond à partir des seules données FootIQ. Pour rédiger ses
              réponses, la question est transmise à des services de modèles de langage
              gratuits (Groq, NVIDIA, Cloudflare, OpenRouter). N’y écris aucune donnée
              personnelle. Les réponses sont générées automatiquement et peuvent comporter
              des erreurs : vérifie les chiffres sur les fiches.
            </p>
          </section>

          <section id="donnees">
            <h2>Données personnelles</h2>
            <p>
              FootIQ ne demande aucun compte et n’utilise ni cookie publicitaire ni outil
              de suivi. Tes recherches récentes et ton choix de thème sont enregistrés
              uniquement dans ton navigateur. Tu peux les effacer en vidant les données du
              site.
            </p>
            <p>
              Comme tout serveur web, l’hébergement conserve des journaux techniques
              (adresse IP, page demandée, date) pour la sécurité et le bon fonctionnement
              du service. Pour toute question, ou pour exercer tes droits (accès,
              rectification, effacement), écris à{' '}
              <a href={`mailto:${EDITOR.contact}`}>{EDITOR.contact}</a>.
            </p>
          </section>

          <section id="propriete">
            <h2>Propriété intellectuelle</h2>
            <p>
              FootIQ n’est affilié à aucun club, aucune ligue, ni à l’UEFA. Les noms,
              logos et photos des clubs et des joueurs appartiennent à leurs propriétaires
              respectifs et ne sont affichés qu’à titre d’illustration.
            </p>
          </section>
        </div>
      </div>
    </article>
  )
}
