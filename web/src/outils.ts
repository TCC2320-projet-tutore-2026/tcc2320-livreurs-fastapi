import { createContext, use, useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { appeler, ErreurApi } from './api.ts'

const nombres = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 })
const dates = new Intl.DateTimeFormat('fr-FR', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'Africa/Lome',
})

export const formaterNombre = (valeur: number) => nombres.format(valeur)
export const formaterDate = (instant: string) => dates.format(new Date(instant))
export const accorder = (nombre: number, singulier: string, pluriel = `${singulier}s`) =>
  `${formaterNombre(nombre)} ${nombre < 2 ? singulier : pluriel}`

export const messageDe = (erreur: unknown) =>
  erreur instanceof ErreurApi ? erreur.message : 'Une erreur est survenue. Réessayez.'

export const animationsPermises = () =>
  window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches ?? false

/** Affiche un court message de confirmation en bas de la page. */
export const Annonce = createContext<(message: string) => void>(() => {})
export const useAnnonce = () => use(Annonce)

interface Etat<T> {
  cle: string
  donnees?: T
  erreur?: string
}

/** Lit une adresse de l'API. Les anciennes données restent là pendant une relecture. */
export function useDonnees<T>(chemin: string) {
  const [version, setVersion] = useState(0)
  const cle = `${chemin}#${version}`
  const [etat, setEtat] = useState<Etat<T>>({ cle: '' })

  useEffect(() => {
    const arret = new AbortController()
    appeler<T>('GET', chemin, undefined, arret.signal).then(
      (donnees) => setEtat({ cle, donnees }),
      (erreur: unknown) => {
        if (!arret.signal.aborted) setEtat({ cle, erreur: messageDe(erreur) })
      },
    )
    return () => arret.abort()
  }, [chemin, cle])

  return {
    donnees: etat.donnees,
    erreur: etat.cle === cle ? etat.erreur : undefined,
    enCours: etat.cle !== cle,
    recharger: useCallback(() => setVersion((v) => v + 1), []),
    remplacer: useCallback(
      (donnees: T) => setEtat((ancien) => ({ ...ancien, donnees })),
      [],
    ),
  }
}

/** Envoi d'un formulaire : un seul à la fois, avec les erreurs de l'API. */
export function useEnvoi() {
  const [enCours, setEnCours] = useState(false)
  const [erreur, setErreur] = useState<ErreurApi>()

  async function envoyer(action: () => Promise<void>) {
    if (enCours) return
    setEnCours(true)
    setErreur(undefined)
    try {
      await action()
    } catch (cause) {
      setErreur(cause instanceof ErreurApi ? cause : new ErreurApi('erreur', messageDe(cause)))
    } finally {
      setEnCours(false)
    }
  }

  return { enCours, erreur, envoyer, oublierErreur: () => setErreur(undefined) }
}

function suivreLAdresse(action: () => void) {
  window.addEventListener('hashchange', action)
  return () => window.removeEventListener('hashchange', action)
}

/** Rubrique ouverte, gardée dans l'adresse pour que « Précédent » et F5 fonctionnent. */
export const useRubrique = () =>
  useSyncExternalStore(suivreLAdresse, () => window.location.hash.slice(1))
