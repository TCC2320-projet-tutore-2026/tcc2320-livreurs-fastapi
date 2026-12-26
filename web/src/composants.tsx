import { useEffect, useId, useRef, useState } from 'react'
import type { InputHTMLAttributes, ReactNode, SubmitEvent } from 'react'
import { TriangleAlert, X } from 'lucide-react'
import type { ErreurApi } from './api.ts'
import { animationsPermises, formaterNombre } from './outils.ts'

/** Choix entre quelques valeurs, avec un fond qui glisse vers la valeur choisie. */
export function Choix<T extends string>(props: {
  nom: string
  options: readonly { valeur: T; texte: string }[]
  valeur: T
  changer: (valeur: T) => void
}) {
  const rang = props.options.findIndex((option) => option.valeur === props.valeur)
  return (
    <div
      className="choix"
      role="group"
      aria-label={props.nom}
      style={{ '--nombre': props.options.length, '--rang': rang }}
    >
      {props.options.map((option) => (
        <button
          key={option.valeur}
          type="button"
          aria-pressed={option.valeur === props.valeur}
          onClick={() => props.changer(option.valeur)}
        >
          {option.texte}
        </button>
      ))}
    </div>
  )
}

/** Nombre qui défile jusqu'à sa nouvelle valeur. */
export function Nombre({ valeur }: { valeur: number }) {
  const [affiche, setAffiche] = useState(() => (animationsPermises() ? 0 : valeur))
  const depart = useRef(affiche)

  useEffect(() => {
    const debut = performance.now()
    const origine = depart.current
    const duree = animationsPermises() ? 700 : 0
    let image = requestAnimationFrame(function avancer(instant) {
      const part = duree ? Math.min(1, Math.max(0, instant - debut) / duree) : 1
      const courant = origine + (valeur - origine) * (1 - (1 - part) ** 3)
      depart.current = courant
      setAffiche(part < 1 ? Math.round(courant) : valeur)
      if (part < 1) image = requestAnimationFrame(avancer)
    })
    return () => cancelAnimationFrame(image)
  }, [valeur])

  return (
    <>
      <span aria-hidden="true">{formaterNombre(affiche)}</span>
      <span className="lecteur">{formaterNombre(valeur)}</span>
    </>
  )
}

const TRAJET = 'M38 168 H112 V104 H206 V150 H292 V62 H372'
const ARRETS = [
  [112, 104],
  [206, 150],
  [292, 62],
  [372, 62],
]

/** Une tournée qui se dessine, arrêt après arrêt. */
export function Trajet() {
  return (
    <svg className="trajet" viewBox="0 0 410 210" aria-hidden="true">
      <path
        className="rues"
        d="M0 104H410M0 168H410M0 62H410M112 0V210M206 0V210M292 0V210M38 0V210M372 0V210M0 20 160 210M250 210 410 110"
      />
      <path className="chemin" d={TRAJET} pathLength="1" />
      <circle className="depart" cx="38" cy="168" r="6" />
      {ARRETS.map(([x, y], rang) => (
        <g key={x} className="arret" style={{ '--rang': rang }}>
          <circle cx={x} cy={y} r="13" />
          <text x={x} y={y + 4.5}>
            {rang + 1}
          </text>
        </g>
      ))}
      <circle className="livreur" r="6" style={{ offsetPath: `path("${TRAJET}")` }} />
    </svg>
  )
}

export function Champ({
  libelle,
  aide,
  erreur,
  ...saisie
}: InputHTMLAttributes<HTMLInputElement> & {
  libelle: string
  aide?: string
  erreur?: string
}) {
  const id = useId()
  return (
    <div className="champ">
      <label htmlFor={id}>{libelle}</label>
      <input
        id={id}
        aria-invalid={erreur ? true : undefined}
        aria-describedby={erreur || aide ? `${id}-note` : undefined}
        {...saisie}
      />
      {(erreur || aide) && (
        <p id={`${id}-note`} className={erreur ? 'note erreur' : 'note'}>
          {erreur ?? aide}
        </p>
      )}
    </div>
  )
}

export function Alerte({ children }: { children: ReactNode }) {
  return (
    <p className="alerte" role="alert">
      <TriangleAlert size={18} aria-hidden="true" />
      <span>{children}</span>
    </p>
  )
}

/** L'erreur générale, sauf si elle est déjà écrite sous un champ. */
export function ErreurEnvoi({ erreur }: { erreur?: ErreurApi }) {
  if (!erreur || Object.keys(erreur.champs).length > 0) return null
  return <Alerte>{erreur.message}</Alerte>
}

/** Ce qu'une rubrique montre tant qu'elle n'a rien à afficher. */
export function Attente({ erreur, reessayer }: { erreur?: string; reessayer: () => void }) {
  if (!erreur) {
    return (
      <div className="carte squelette" role="status">
        <span className="lecteur">Chargement</span>
      </div>
    )
  }
  return (
    <div className="carte vide">
      <Alerte>{erreur}</Alerte>
      <button type="button" className="bouton" onClick={reessayer}>
        Réessayer
      </button>
    </div>
  )
}

/** Fenêtre par-dessus la page. Échap et la croix la ferment. */
export function Dialogue(props: {
  titre: string
  fermer: () => void
  envoyer: () => void
  children: ReactNode
}) {
  const fenetre = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    fenetre.current?.showModal()
    // Le navigateur choisirait la croix.
    fenetre.current?.querySelector<HTMLElement>('input, textarea')?.focus()
  }, [])

  function valider(evenement: SubmitEvent) {
    evenement.preventDefault()
    props.envoyer()
  }

  return (
    <dialog ref={fenetre} aria-labelledby={id} onClose={props.fermer}>
      <form onSubmit={valider} noValidate>
        <header>
          <h2 id={id}>{props.titre}</h2>
          <button
            type="button"
            className="rond"
            aria-label="Fermer"
            onClick={() => fenetre.current?.close()}
          >
            <X size={18} />
          </button>
        </header>
        {props.children}
      </form>
    </dialog>
  )
}
