import { useId, useState } from 'react'
import type { SubmitEvent } from 'react'
import { Minus, Plus } from 'lucide-react'
import type { Reglages } from './api.ts'
import { appeler } from './api.ts'
import { Attente, ErreurEnvoi } from './composants.tsx'
import { accorder, formaterNombre, useAnnonce, useDonnees, useEnvoi } from './outils.ts'

type Cle = keyof Reglages

interface Reglage {
  cle: Cle
  titre: string
  unite: string
  min: number
  max: number
  pas: number
  /** L'effet concret de la valeur choisie. */
  effet: (valeur: number) => string
}

const GROUPES: { titre: string; reglages: Reglage[] }[] = [
  {
    titre: 'Signalements',
    reglages: [
      {
        cle: 'seuilValidation',
        titre: 'Valider un signalement',
        unite: 'livreurs',
        min: 2,
        max: 20,
        pas: 1,
        effet: (n) => `Une rue est écartée quand ${n} livreurs différents disent la même chose.`,
      },
      {
        cle: 'seuilReintegration',
        titre: 'Remettre une rue',
        unite: 'livreurs',
        min: 1,
        max: 3,
        pas: 1,
        effet: (n) =>
          n === 1
            ? 'Elle revient dès qu\'un livreur la déclare praticable.'
            : `Elle revient quand ${n} livreurs la déclarent praticable.`,
      },
    ],
  },
  {
    titre: 'Calcul des tournées',
    reglages: [
      {
        cle: 'dureeArretMin',
        titre: 'Durée d\'un arrêt',
        unite: 'min',
        min: 0,
        max: 60,
        pas: 1,
        effet: (n) =>
          `Une tournée de 10 colis compte ${accorder(10 * n, 'minute')} d'arrêts, en plus des trajets.`,
      },
      {
        cle: 'facteurPenalite',
        titre: 'Pénalité d\'embouteillage',
        unite: 'fois',
        min: 1,
        max: 5,
        pas: 0.1,
        effet: (n) => `Un trajet embouteillé de 10 minutes compte pour ${formaterNombre(10 * n)}.`,
      },
      {
        cle: 'ecartMaxMetres',
        titre: 'Écart toléré au chemin',
        unite: 'm',
        min: 20,
        max: 1000,
        pas: 10,
        effet: (n) => `Au-delà de ${n} mètres, trois fois de suite, le chemin est recalculé.`,
      },
    ],
  },
]

const REGLAGES = GROUPES.flatMap((groupe) => groupe.reglages)

type Saisie = Record<Cle, string>

const ecrire = (reglages: Reglages) =>
  Object.fromEntries(
    REGLAGES.map(({ cle }) => [cle, String(reglages[cle]).replace('.', ',')]),
  ) as Saisie

/** Rien si la saisie n'est pas une valeur permise. */
function lire({ min, max, pas }: Reglage, texte: string): number | undefined {
  const propre = texte.trim().replace(',', '.')
  if (!/^\d+(\.\d+)?$/.test(propre)) return undefined
  const valeur = Number(propre)
  if (valeur < min || valeur > max) return undefined
  if (Number.isInteger(pas) && !Number.isInteger(valeur)) return undefined
  return valeur
}

export default function Parametres() {
  const { donnees, erreur, recharger, remplacer } = useDonnees<Reglages>('/parametres')
  return (
    <>
      <div className="entete">
        <div>
          <h1>Paramètres</h1>
          <p className="intro">
            Un changement s'applique au prochain signalement et au prochain calcul.
          </p>
        </div>
      </div>
      {donnees ? (
        <Formulaire reglages={donnees} enregistre={remplacer} />
      ) : (
        <Attente erreur={erreur} reessayer={recharger} />
      )}
    </>
  )
}

function Formulaire(props: { reglages: Reglages; enregistre: (reglages: Reglages) => void }) {
  const [saisie, setSaisie] = useState(() => ecrire(props.reglages))
  const { enCours, erreur, envoyer, oublierErreur } = useEnvoi()
  const annoncer = useAnnonce()

  const valeurs = REGLAGES.map((reglage) => [reglage.cle, lire(reglage, saisie[reglage.cle])])
  const correct = valeurs.every(([, valeur]) => valeur !== undefined)
  const modifie = valeurs.some(([cle, valeur]) => valeur !== props.reglages[cle as Cle])

  function valider(evenement: SubmitEvent) {
    evenement.preventDefault()
    if (!correct || !modifie) return
    void envoyer(async () => {
      const nouveaux = await appeler<Reglages>(
        'PUT',
        '/parametres',
        Object.fromEntries(valeurs),
      )
      props.enregistre(nouveaux)
      setSaisie(ecrire(nouveaux))
      annoncer('Paramètres enregistrés')
    })
  }

  return (
    <form className="parametres" onSubmit={valider} noValidate>
      {GROUPES.map((groupe) => (
        <section key={groupe.titre} className="carte">
          <h2>{groupe.titre}</h2>
          {groupe.reglages.map((reglage) => (
            <Ligne
              key={reglage.cle}
              reglage={reglage}
              texte={saisie[reglage.cle]}
              changer={(texte) => setSaisie({ ...saisie, [reglage.cle]: texte })}
            />
          ))}
        </section>
      ))}
      {/* Une valeur refusée par l'API seulement : ses limites et les nôtres diffèrent. */}
      {erreur && Object.keys(erreur.champs).length > 0 ? (
        <p className="note erreur">{Object.values(erreur.champs).join(' ')}</p>
      ) : (
        <ErreurEnvoi erreur={erreur} />
      )}
      <div className={modifie ? 'enregistrer visible' : 'enregistrer'} inert={!modifie}>
        <p>{correct ? 'Modifications non enregistrées' : 'Corrigez les valeurs en rouge'}</p>
        <button
          type="button"
          className="bouton"
          onClick={() => {
            oublierErreur()
            setSaisie(ecrire(props.reglages))
          }}
        >
          Annuler
        </button>
        <button type="submit" className="bouton principal" disabled={!correct || enCours}>
          Enregistrer
        </button>
      </div>
    </form>
  )
}

function Ligne(props: { reglage: Reglage; texte: string; changer: (texte: string) => void }) {
  const { titre, unite, min, max, pas, effet } = props.reglage
  const id = useId()
  const valeur = lire(props.reglage, props.texte)

  function ajouter(ecart: number) {
    const nombre = Number(props.texte.replace(',', '.'))
    const base = Number.isFinite(nombre) ? nombre : min
    const suivant = Math.min(max, Math.max(min, base + ecart))
    props.changer(String(Math.round(suivant * 10) / 10).replace('.', ','))
  }

  return (
    <div className="reglage">
      <div>
        <label htmlFor={id}>{titre}</label>
        <p id={`${id}-note`} className={valeur === undefined ? 'note erreur' : 'note'}>
          {valeur === undefined
            ? `Entrez un nombre${Number.isInteger(pas) ? ' entier' : ''} de ${min} à ${max}.`
            : effet(valeur)}
        </p>
      </div>
      <div className="compteur">
        <button
          type="button"
          className="rond"
          aria-label={`Diminuer : ${titre}`}
          disabled={valeur === min}
          onClick={() => ajouter(-pas)}
        >
          <Minus size={16} />
        </button>
        <input
          id={id}
          inputMode={Number.isInteger(pas) ? 'numeric' : 'decimal'}
          autoComplete="off"
          value={props.texte}
          onChange={(e) => props.changer(e.target.value)}
          aria-invalid={valeur === undefined ? true : undefined}
          aria-describedby={`${id}-note`}
        />
        <span>{unite}</span>
        <button
          type="button"
          className="rond"
          aria-label={`Augmenter : ${titre}`}
          disabled={valeur === max}
          onClick={() => ajouter(pas)}
        >
          <Plus size={16} />
        </button>
      </div>
    </div>
  )
}
