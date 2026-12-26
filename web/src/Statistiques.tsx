import { useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { Activite, Administrateur, Periode, Statistiques as Donnees } from './api.ts'
import { Alerte, Attente, Choix, Nombre, Trajet } from './composants.tsx'
import { etiqueter, graduer, nommer } from './graphique.ts'
import { accorder, formaterNombre, useDonnees } from './outils.ts'

const PERIODES = [
  { valeur: 'SEPT_JOURS', texte: '7 jours' },
  { valeur: 'TRENTE_JOURS', texte: '30 jours' },
  { valeur: 'DOUZE_MOIS', texte: '12 mois' },
  { valeur: 'TOUT', texte: 'Tout' },
] as const satisfies { valeur: Periode; texte: string }[]

type Mesure = Exclude<keyof Activite, 'debut'>
const MESURES = [
  { valeur: 'colisLivres', texte: 'Colis' },
  { valeur: 'tourneesTerminees', texte: 'Tournées' },
  { valeur: 'signalementsRecus', texte: 'Signalements' },
] as const satisfies { valeur: Mesure; texte: string }[]

const COMPTER: Record<Mesure, (nombre: number) => string> = {
  colisLivres: (n) => accorder(n, 'colis livré', 'colis livrés'),
  tourneesTerminees: (n) => accorder(n, 'tournée terminée', 'tournées terminées'),
  signalementsRecus: (n) => accorder(n, 'signalement reçu', 'signalements reçus'),
}

export default function Statistiques({ admin }: { admin: Administrateur }) {
  const [periode, setPeriode] = useState<Periode>('TRENTE_JOURS')
  const { donnees, erreur, enCours, recharger } = useDonnees<Donnees>(
    `/statistiques?periode=${periode}`,
  )
  return (
    <>
      <div className="entete">
        <h1>
          Bonjour, <span>{admin.nom}</span>
        </h1>
        <Choix nom="Période" options={PERIODES} valeur={periode} changer={setPeriode} />
      </div>
      {!donnees && <Attente erreur={erreur} reessayer={recharger} />}
      {donnees && (
        <>
          {erreur && <Alerte>{erreur}</Alerte>}
          <Tableau donnees={donnees} enCours={enCours} />
        </>
      )}
    </>
  )
}

function Tableau({ donnees, enCours }: { donnees: Donnees; enCours: boolean }) {
  const marques = donnees.colisLivres + donnees.clientsAbsents
  return (
    <div className="mosaique" aria-busy={enCours}>
      <section className="carte verte colis">
        <h2>Colis livrés</h2>
        <p className="grand">
          <Nombre valeur={donnees.colisLivres} />
        </p>
        <p>
          {marques > 0
            ? `${formaterNombre((100 * donnees.colisLivres) / marques)} % des livraisons, ${accorder(donnees.clientsAbsents, 'client absent', 'clients absents')}`
            : 'Aucune livraison sur cette période'}
        </p>
        <Trajet />
      </section>

      <section className="carte tournees">
        <h2>Tournées terminées</h2>
        <p className="grand">
          <Nombre valeur={donnees.tourneesTerminees} />
        </p>
        {donnees.tourneesTerminees > 0 && (
          <p className="discret">
            {accorder(marques / donnees.tourneesTerminees, 'colis', 'colis')} par tournée en
            moyenne
          </p>
        )}
      </section>

      <Evolution activites={donnees.evolution} parMois={donnees.parMois} />

      <section className="carte livreurs">
        <h2>Livreurs actifs</h2>
        <p className="grand">
          <Nombre valeur={donnees.livreursActifs} />
          <small> sur {accorder(donnees.livreursInscrits, 'inscrit')}</small>
        </p>
        <p className="discret">
          {donnees.livreursSuspendus > 0
            ? accorder(donnees.livreursSuspendus, 'compte suspendu', 'comptes suspendus')
            : 'Aucun compte suspendu'}
        </p>
      </section>

      <FinDeTournee ecart={donnees.ecartFin} />
      <Signalements donnees={donnees} />
    </div>
  )
}

function Evolution({ activites, parMois }: { activites: Activite[]; parMois: boolean }) {
  const [mesure, setMesure] = useState<Mesure>('colisLivres')
  const [survol, setSurvol] = useState<number>()
  const valeurs = activites.map((activite) => activite[mesure])
  const maximum = Math.max(0, ...valeurs)
  const graduations = graduer(maximum)
  const sommet = graduations[graduations.length - 1]
  // Sans survol, la bulle montre la meilleure barre.
  const actif = survol !== undefined && survol < valeurs.length ? survol : valeurs.indexOf(maximum)

  function deplacer(evenement: KeyboardEvent) {
    const pas = { ArrowLeft: -1, ArrowRight: 1 }[evenement.key]
    if (!pas) return
    evenement.preventDefault()
    setSurvol(Math.min(valeurs.length - 1, Math.max(0, actif + pas)))
  }

  return (
    <section className="carte evolution">
      <div className="ligne">
        <h2>{parMois ? 'Activité par mois' : 'Activité par jour'}</h2>
        <Choix nom="Mesure" options={MESURES} valeur={mesure} changer={setMesure} />
      </div>
      {maximum === 0 ? (
        <p className="rien">Rien à montrer sur cette période.</p>
      ) : (
        <>
          <div
            className="graphique"
            role="group"
            aria-label="Graphique, à parcourir avec les flèches gauche et droite"
            tabIndex={0}
            onKeyDown={deplacer}
            onBlur={() => setSurvol(undefined)}
            onPointerLeave={() => setSurvol(undefined)}
          >
            <div className="graduations" aria-hidden="true">
              {graduations.map((valeur) => (
                <span key={valeur} style={{ bottom: `${(100 * valeur) / sommet}%` }}>
                  <b>{formaterNombre(valeur)}</b>
                </span>
              ))}
            </div>
            <div className="barres" key={`${mesure}-${activites.length}`} aria-hidden="true">
              {activites.map((activite, rang) => (
                <div
                  key={activite.debut}
                  className={rang === actif ? 'barre-zone active' : 'barre-zone'}
                  onPointerEnter={() => setSurvol(rang)}
                >
                  <div
                    className="barre-valeur"
                    style={{
                      height: `${(100 * valeurs[rang]) / sommet}%`,
                      '--part': rang / activites.length,
                    }}
                  />
                  <span>{etiqueter(activites, rang, parMois)}</span>
                </div>
              ))}
            </div>
            <p
              className="bulle"
              aria-live="polite"
              style={{
                '--x': (actif + 0.5) / valeurs.length,
                '--y': valeurs[actif] / sommet,
              }}
            >
              <strong>{COMPTER[mesure](valeurs[actif])}</strong>
              <span>{nommer(activites[actif], parMois)}</span>
            </p>
          </div>
          <table className="lecteur">
            <caption>{MESURES.find((m) => m.valeur === mesure)?.texte}</caption>
            <tbody>
              {activites.map((activite, rang) => (
                <tr key={activite.debut}>
                  <th scope="row">{nommer(activite, parMois)}</th>
                  <td>{valeurs[rang]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}

function FinDeTournee({ ecart }: { ecart: Donnees['ecartFin'] }) {
  const { medianMin, medianParArretMin, tourneesComparees } = ecart
  if (medianMin === null || medianParArretMin === null) {
    return (
      <section className="carte fin">
        <h2>Fin des tournées</h2>
        <p className="discret">
          L'écart avec l'heure prévue s'affichera après la première tournée terminée.
        </p>
      </section>
    )
  }
  const correction = Math.round(medianParArretMin)
  return (
    <section className="carte fin">
      <h2>Fin des tournées</h2>
      <p className="grand">
        {formaterNombre(Math.abs(medianMin))}
        <small>
          {' '}
          min {medianMin < 0 ? 'en avance' : medianMin > 0 ? 'de retard' : "d'écart"}
        </small>
      </p>
      <p className="discret">
        Écart habituel avec l'heure prévue, sur {accorder(tourneesComparees, 'tournée')}.{' '}
        {correction === 0 ? (
          "La durée d'un arrêt est bien réglée."
        ) : (
          <>
            Pour des heures plus justes, {correction > 0 ? 'ajoutez' : 'retirez'}{' '}
            {Math.abs(correction)} min à la <a href="#parametres">durée d'un arrêt</a>.
          </>
        )}
      </p>
    </section>
  )
}

function Signalements({ donnees }: { donnees: Donnees }) {
  const { signalementsRecus: recus, signalementsValides, signalementsContredits } = donnees
  const parts = [
    { cle: 'valides', texte: 'Validés', nombre: signalementsValides },
    {
      cle: 'attente',
      texte: 'En attente ou retirés',
      nombre: recus - signalementsValides - signalementsContredits,
    },
    { cle: 'contredits', texte: 'Contredits', nombre: signalementsContredits },
  ]
  return (
    <section className="carte signalements">
      <h2>Signalements reçus</h2>
      <p className="grand">
        <Nombre valeur={recus} />
      </p>
      {recus > 0 && (
        <div className="parts" aria-hidden="true">
          {parts
            .filter((part) => part.nombre > 0)
            .map((part) => (
              <span key={part.cle} className={part.cle} style={{ flexGrow: part.nombre }} />
            ))}
        </div>
      )}
      <ul className="legende">
        {parts.map((part) => (
          <li key={part.cle} className={part.cle}>
            {part.texte} <strong>{formaterNombre(part.nombre)}</strong>
          </li>
        ))}
      </ul>
    </section>
  )
}
