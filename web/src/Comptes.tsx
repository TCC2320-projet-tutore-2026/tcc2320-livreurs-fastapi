import { useState } from 'react'
import { ChevronDown, MapPin } from 'lucide-react'
import type { CompteRepere, Decision, SignalementContredit } from './api.ts'
import { appeler } from './api.ts'
import { Alerte, Attente, Dialogue, ErreurEnvoi } from './composants.tsx'
import { accorder, formaterDate, useAnnonce, useDonnees, useEnvoi } from './outils.ts'

const ENGINS = { MOTO: 'Moto', VOITURE: 'Voiture' }

function decrire({ type, enginConcerne }: SignalementContredit) {
  if (type === 'ROUTE_DEGRADEE') return 'Route dégradée'
  if (type === 'EMBOUTEILLAGE') return 'Embouteillage'
  if (type === 'ROUTE_PRATICABLE') return 'Route praticable'
  return enginConcerne === 'MOTO' ? 'Voie interdite aux motos' : 'Voie interdite aux voitures'
}

function adresseDeLaRue({ route }: SignalementContredit) {
  const [longitude, latitude] = route.traceGeoJson.coordinates[0][0]
  return `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=17/${latitude}/${longitude}`
}

export default function Comptes() {
  const { donnees, erreur, recharger } = useDonnees<CompteRepere[]>('/comptes-reperes')
  const [ouvert, setOuvert] = useState<string>()
  const [aSuspendre, setASuspendre] = useState<CompteRepere>()
  const reactivation = useEnvoi()
  const annoncer = useAnnonce()

  function reactiver(compte: CompteRepere) {
    void reactivation.envoyer(async () => {
      await appeler('DELETE', `/livreurs/${compte.id}/suspension`)
      annoncer(`Compte de ${compte.nom} réactivé`)
      recharger()
    })
  }

  return (
    <>
      <div className="entete">
        <div>
          <h1>Comptes repérés</h1>
          <p className="intro">
            Un signalement est contredit quand assez de livreurs ont dit le contraire. À vous de
            décider si le compte doit être suspendu.
          </p>
        </div>
      </div>
      <ErreurEnvoi erreur={reactivation.erreur} />
      {donnees && erreur && <Alerte>{erreur}</Alerte>}
      {!donnees && <Attente erreur={erreur} reessayer={recharger} />}
      {donnees?.length === 0 && (
        <div className="carte vide">
          <h2>Aucun compte repéré</h2>
          <p className="discret">
            Les livreurs dont un signalement est contredit apparaîtront ici.
          </p>
        </div>
      )}
      {donnees && donnees.length > 0 && (
        <ul className="carte liste">
          {donnees.map((compte) => (
            <li key={compte.id} className={ouvert === compte.id ? 'ouvert' : undefined}>
              <div className="rangee">
                <button
                  type="button"
                  className="deplier"
                  aria-expanded={ouvert === compte.id}
                  onClick={() => setOuvert(ouvert === compte.id ? undefined : compte.id)}
                >
                  <ChevronDown size={18} aria-hidden="true" />
                  <span className="qui">
                    <strong>{compte.nom}</strong>
                    <span>
                      {compte.email}, {ENGINS[compte.engin].toLowerCase()}
                    </span>
                  </span>
                </button>
                <p className="mesure">
                  <strong>{accorder(compte.nombreContredits, 'contredit')}</strong>
                  <span>sur {accorder(compte.nombreSignalements, 'signalement')}</span>
                </p>
                <span className={`etat ${compte.statutCompte.toLowerCase()}`}>
                  {compte.statutCompte === 'ACTIF' ? 'Actif' : 'Suspendu'}
                </span>
                {compte.statutCompte === 'ACTIF' ? (
                  <button
                    type="button"
                    className="bouton danger"
                    onClick={() => setASuspendre(compte)}
                  >
                    Suspendre
                  </button>
                ) : (
                  <button
                    type="button"
                    className="bouton"
                    disabled={reactivation.enCours}
                    onClick={() => reactiver(compte)}
                  >
                    Réactiver
                  </button>
                )}
              </div>
              {ouvert === compte.id && <Detail key={compte.statutCompte} compte={compte} />}
            </li>
          ))}
        </ul>
      )}
      {aSuspendre && (
        <Suspendre
          compte={aSuspendre}
          fermer={() => setASuspendre(undefined)}
          suspendu={() => {
            setASuspendre(undefined)
            annoncer(`Compte de ${aSuspendre.nom} suspendu`)
            recharger()
          }}
        />
      )}
    </>
  )
}

function Detail({ compte }: { compte: CompteRepere }) {
  const { donnees, erreur } = useDonnees<SignalementContredit[]>(
    `/livreurs/${compte.id}/signalements-contredits`,
  )
  const decisions = useDonnees<Decision[]>(`/livreurs/${compte.id}/decisions`)
  return (
    <div className="detail">
      {compte.motifSuspension && (
        <p>
          <strong>Motif de la suspension :</strong> {compte.motifSuspension}
        </p>
      )}
      {decisions.erreur && <Alerte>{decisions.erreur}</Alerte>}
      {decisions.donnees?.map(({ type, motif, priseLe, nomAdministrateur }) => (
        <p key={priseLe} className="discret">
          {type === 'SUSPENSION' ? 'Suspendu' : 'Réactivé'} par {nomAdministrateur},{' '}
          <time dateTime={priseLe}>{formaterDate(priseLe)}</time>
          {motif && motif !== compte.motifSuspension && ` : ${motif}`}
        </p>
      ))}
      {erreur && !decisions.erreur && <Alerte>{erreur}</Alerte>}
      {!donnees && !erreur && <p className="discret">Chargement des signalements</p>}
      {donnees?.length === 0 && <p className="discret">Aucun signalement contredit.</p>}
      {donnees && donnees.length > 0 && (
        <ul>
          {donnees.map((signalement) => (
            <li key={signalement.id}>
              <strong>{decrire(signalement)}</strong>
              <span>{signalement.route.nomVoie ?? 'Rue sans nom'}</span>
              <time dateTime={signalement.horodatage}>{formaterDate(signalement.horodatage)}</time>
              <a href={adresseDeLaRue(signalement)} target="_blank" rel="noreferrer">
                <MapPin size={16} aria-hidden="true" />
                Voir sur la carte
              </a>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Suspendre(props: { compte: CompteRepere; fermer: () => void; suspendu: () => void }) {
  const [motif, setMotif] = useState('')
  const [vide, setVide] = useState(false)
  const { enCours, erreur, envoyer } = useEnvoi()
  const probleme = vide ? 'Écrivez un motif.' : erreur?.champs.motif

  function valider() {
    setVide(!motif.trim())
    if (!motif.trim()) return
    void envoyer(async () => {
      await appeler('PUT', `/livreurs/${props.compte.id}/suspension`, { motif })
      props.suspendu()
    })
  }

  return (
    <Dialogue
      titre={`Suspendre ${props.compte.nom} ?`}
      fermer={props.fermer}
      envoyer={valider}
    >
      <p>
        Ce livreur ne pourra plus utiliser l'application, et ses signalements ne compteront plus.
        Vous pourrez réactiver son compte à tout moment.
      </p>
      <div className="champ">
        <label htmlFor="motif">Motif</label>
        <textarea
          id="motif"
          rows={3}
          maxLength={500}
          value={motif}
          // Le motif tient sur une ligne : l'API refuse les retours à la ligne.
          onChange={(e) => setMotif(e.target.value.replace(/\s*\n\s*/g, ' '))}
          aria-invalid={probleme ? true : undefined}
          aria-describedby="motif-note"
        />
        <p id="motif-note" className={probleme ? 'note erreur' : 'note'}>
          {probleme ?? 'Le livreur le lira quand il ouvrira l\'application.'}
        </p>
      </div>
      <ErreurEnvoi erreur={erreur} />
      <footer>
        <button type="button" className="bouton" onClick={props.fermer}>
          Annuler
        </button>
        <button type="submit" className="bouton danger plein" disabled={enCours}>
          Suspendre
        </button>
      </footer>
    </Dialogue>
  )
}
