/** Seul point de contact avec l'API. */

const ADRESSE: string = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'
const CLE_JETON = 'jeton'

export type Engin = 'MOTO' | 'VOITURE'
export type Periode = 'SEPT_JOURS' | 'TRENTE_JOURS' | 'DOUZE_MOIS' | 'TOUT'

export interface Administrateur {
  id: string
  nom: string
  email: string
}

export interface Membre extends Administrateur {
  enAttente: boolean
}

export interface CompteRepere {
  id: string
  nom: string
  email: string
  engin: Engin
  statutCompte: 'ACTIF' | 'SUSPENDU'
  motifSuspension: string | null
  nombreContredits: number
  nombreSignalements: number
}

export interface Decision {
  type: 'SUSPENSION' | 'REACTIVATION'
  motif: string | null
  priseLe: string
  nomAdministrateur: string
}

export interface SignalementContredit {
  id: string
  type: 'ROUTE_DEGRADEE' | 'EMBOUTEILLAGE' | 'VOIE_INTERDITE' | 'ROUTE_PRATICABLE'
  enginConcerne: Engin | null
  horodatage: string
  route: {
    nomVoie: string | null
    /** MultiLineString, en [longitude, latitude]. */
    traceGeoJson: { coordinates: [number, number][][] }
  }
}

export interface Reglages {
  seuilValidation: number
  seuilReintegration: number
  facteurPenalite: number
  dureeArretMin: number
  ecartMaxMetres: number
}

export interface Activite {
  debut: string
  colisLivres: number
  tourneesTerminees: number
  signalementsRecus: number
}

export interface Statistiques {
  parMois: boolean
  evolution: Activite[]
  livreursInscrits: number
  livreursSuspendus: number
  livreursActifs: number
  tourneesTerminees: number
  colisLivres: number
  clientsAbsents: number
  signalementsRecus: number
  signalementsValides: number
  signalementsContredits: number
  ecartFin: {
    tourneesComparees: number
    medianMin: number | null
    medianParArretMin: number | null
  }
}

export class ErreurApi extends Error {
  readonly code: string
  /** Message par champ du formulaire, quand la saisie est refusée. */
  readonly champs: Record<string, string>

  constructor(code: string, message: string, champs: Record<string, string> = {}) {
    super(message)
    this.code = code
    this.champs = champs
  }
}

// Dans l'onglet seulement : fermer le navigateur déconnecte, l'ordinateur est parfois partagé.
export const lireJeton = () => sessionStorage.getItem(CLE_JETON)
export const garderJeton = (jeton: string) => sessionStorage.setItem(CLE_JETON, jeton)
export const oublierJeton = () => sessionStorage.removeItem(CLE_JETON)

let quandDeconnecte = () => {}

/** Appelée quand l'API ne reconnaît plus la session : expirée ou accès retiré. */
export function surveillerLaSession(action: () => void) {
  quandDeconnecte = action
}

export async function appeler<T = void>(
  methode: 'GET' | 'POST' | 'PUT' | 'DELETE',
  chemin: string,
  corps?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const jeton = lireJeton()
  const entetes: Record<string, string> = {}
  if (corps !== undefined) entetes['Content-Type'] = 'application/json'
  if (jeton) entetes.Authorization = `Bearer ${jeton}`

  let reponse: Response
  try {
    reponse = await fetch(`${ADRESSE}/administration${chemin}`, {
      method: methode,
      headers: entetes,
      body: corps === undefined ? undefined : JSON.stringify(corps),
      signal,
    })
  } catch (erreur) {
    if (signal?.aborted) throw erreur
    throw new ErreurApi(
      'serveur_injoignable',
      'Le serveur ne répond pas. Vérifiez votre connexion, puis réessayez.',
    )
  }
  if (reponse.status === 204) return undefined as T
  const contenu = await reponse.json().catch(() => null)
  if (reponse.ok && contenu !== null) return contenu as T
  if (contenu?.code === 'non_connecte') quandDeconnecte()
  throw new ErreurApi(
    contenu?.code ?? 'erreur',
    contenu?.message ?? 'Une erreur est survenue. Réessayez.',
    contenu?.champs,
  )
}
