import { useState } from 'react'
import { Plus } from 'lucide-react'
import type { Administrateur, Membre } from './api.ts'
import { appeler } from './api.ts'
import { Alerte, Attente, Champ, Dialogue, ErreurEnvoi } from './composants.tsx'
import { useAnnonce, useDonnees, useEnvoi } from './outils.ts'

export default function Administrateurs({ admin }: { admin: Administrateur }) {
  const { donnees, erreur, recharger } = useDonnees<Membre[]>('/administrateurs')
  const [ajout, setAjout] = useState(false)
  const [aRetirer, setARetirer] = useState<Membre>()
  const annoncer = useAnnonce()

  return (
    <>
      <div className="entete">
        <div>
          <h1>Administrateurs</h1>
          <p className="intro">Tous ont les mêmes droits sur cette page.</p>
        </div>
        <button type="button" className="bouton principal" onClick={() => setAjout(true)}>
          <Plus size={18} aria-hidden="true" />
          Ajouter une personne
        </button>
      </div>
      {donnees && erreur && <Alerte>{erreur}</Alerte>}
      {!donnees && <Attente erreur={erreur} reessayer={recharger} />}
      {donnees && (
        <ul className="carte liste">
          {donnees.map((membre) => (
            <li key={membre.id}>
              <div className="rangee">
                <span className="initiale" aria-hidden="true">
                  {membre.nom.slice(0, 1).toUpperCase()}
                </span>
                <span className="qui">
                  <strong>{membre.nom}</strong>
                  <span>{membre.email}</span>
                </span>
                <span className={membre.enAttente ? 'etat attente' : 'etat actif'}>
                  {membre.enAttente ? 'Invitation envoyée' : 'Actif'}
                </span>
                {membre.id === admin.id ? (
                  <span className="vous">Vous</span>
                ) : (
                  <button
                    type="button"
                    className="bouton danger"
                    aria-label={`Retirer ${membre.nom}`}
                    onClick={() => setARetirer(membre)}
                  >
                    Retirer
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {ajout && (
        <Ajouter
          fermer={() => setAjout(false)}
          ajoute={(membre) => {
            setAjout(false)
            annoncer(`Invitation envoyée à ${membre.email}`)
            recharger()
          }}
        />
      )}
      {aRetirer && (
        <Retirer
          membre={aRetirer}
          fermer={() => setARetirer(undefined)}
          retire={() => {
            setARetirer(undefined)
            annoncer(`Accès de ${aRetirer.nom} retiré`)
            recharger()
          }}
        />
      )}
    </>
  )
}

function Ajouter(props: { fermer: () => void; ajoute: (membre: Membre) => void }) {
  const [nom, setNom] = useState('')
  const [email, setEmail] = useState('')
  const [vide, setVide] = useState<Record<string, string>>({})
  const { enCours, erreur, envoyer } = useEnvoi()
  const champs = { ...erreur?.champs, ...vide }

  function valider() {
    const manquants: Record<string, string> = {}
    if (!nom.trim()) manquants.nom = 'Entrez son nom.'
    if (!email.trim()) manquants.email = 'Entrez son adresse email.'
    setVide(manquants)
    if (Object.keys(manquants).length > 0) return
    void envoyer(async () => {
      const corps = { nom, email: email.trim() }
      props.ajoute(await appeler<Membre>('POST', '/administrateurs', corps))
    })
  }

  return (
    <Dialogue titre="Ajouter une personne" fermer={props.fermer} envoyer={valider}>
      <p>
        Elle recevra un code par email, valable 24 heures, pour choisir elle-même son mot de passe.
      </p>
      <Champ
        libelle="Nom"
        autoComplete="off"
        maxLength={100}
        value={nom}
        onChange={(e) => setNom(e.target.value)}
        erreur={champs.nom}
      />
      <Champ
        libelle="Adresse email"
        type="email"
        autoComplete="off"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        erreur={champs.email}
      />
      <ErreurEnvoi erreur={erreur} />
      <footer>
        <button type="button" className="bouton" onClick={props.fermer}>
          Annuler
        </button>
        <button type="submit" className="bouton principal" disabled={enCours}>
          Envoyer l'invitation
        </button>
      </footer>
    </Dialogue>
  )
}

function Retirer(props: { membre: Membre; fermer: () => void; retire: () => void }) {
  const { enCours, erreur, envoyer } = useEnvoi()
  return (
    <Dialogue
      titre={`Retirer l'accès de ${props.membre.nom} ?`}
      fermer={props.fermer}
      envoyer={() =>
        void envoyer(async () => {
          await appeler('DELETE', `/administrateurs/${props.membre.id}`)
          props.retire()
        })
      }
    >
      <p>Cette personne sera déconnectée tout de suite. Vous pourrez l'inviter à nouveau.</p>
      <ErreurEnvoi erreur={erreur} />
      <footer>
        <button type="button" className="bouton" onClick={props.fermer}>
          Annuler
        </button>
        <button type="submit" className="bouton danger plein" disabled={enCours}>
          Retirer l'accès
        </button>
      </footer>
    </Dialogue>
  )
}
