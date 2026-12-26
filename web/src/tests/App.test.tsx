import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test } from 'vitest'
import App from '../App.tsx'
import type { CompteRepere, Decision, Membre, Reglages, Statistiques } from '../api.ts'
import { erreur, simulerLApi } from './faux-serveur.ts'

const AMA = { id: 'ama', nom: 'Ama', email: 'ama@exemple.tg' }
const STATISTIQUES: Statistiques = {
  parMois: false,
  evolution: [
    { debut: '2026-12-25', colisLivres: 12, tourneesTerminees: 2, signalementsRecus: 0 },
    { debut: '2026-12-26', colisLivres: 5, tourneesTerminees: 3, signalementsRecus: 0 },
  ],
  livreursInscrits: 4,
  livreursSuspendus: 1,
  livreursActifs: 3,
  tourneesTerminees: 5,
  colisLivres: 17,
  clientsAbsents: 3,
  signalementsRecus: 10,
  signalementsValides: 6,
  signalementsContredits: 1,
  ecartFin: { tourneesComparees: 5, medianMin: 12, medianParArretMin: 2.2 },
}
const REGLAGES: Reglages = {
  seuilValidation: 3,
  seuilReintegration: 2,
  facteurPenalite: 1.5,
  dureeArretMin: 5,
  ecartMaxMetres: 50,
}

let serveur: Record<string, Parameters<typeof simulerLApi>[0][string]>

beforeEach(() => {
  serveur = {
    'GET /moi': (_, jeton) =>
      jeton === 'Bearer bon' ? [200, AMA] : [401, erreur('non_connecte', 'Non connecté.')],
    'GET /statistiques': () => [200, STATISTIQUES],
    'GET /parametres': () => [200, REGLAGES],
    'GET /comptes-reperes': () => [200, []],
    'GET /administrateurs': () => [200, [{ ...AMA, enAttente: false }]],
    'POST /deconnexion': () => [204],
  }
})

async function ouvrir(rubrique = '') {
  sessionStorage.setItem('jeton', 'bon')
  window.location.hash = rubrique
  const appels = simulerLApi(serveur)
  render(<App />)
  await screen.findByRole('navigation')
  return { appels, souris: userEvent.setup() }
}

test('rien ne s\'affiche ni ne se demande sans être connecté', () => {
  const appels = simulerLApi(serveur)
  window.location.hash = 'parametres'
  render(<App />)
  expect(screen.getByRole('heading', { name: 'Connexion' })).toBeTruthy()
  expect(screen.queryByRole('navigation')).toBeNull()
  expect(appels).toEqual([])
})

test('se connecter, puis se déconnecter', async () => {
  serveur['POST /connexion'] = (corps) =>
    (corps as { motDePasse: string }).motDePasse === 'juste'
      ? [200, { jeton: 'bon', administrateur: AMA }]
      : [401, erreur('identifiants_invalides', 'Email ou mot de passe incorrect.')]
  const appels = simulerLApi(serveur)
  const souris = userEvent.setup()
  render(<App />)

  await souris.click(screen.getByRole('button', { name: 'Se connecter' }))
  expect(screen.getByText('Entrez votre adresse email.')).toBeTruthy()
  expect(appels).toEqual([])

  await souris.type(screen.getByLabelText('Adresse email'), AMA.email)
  await souris.type(screen.getByLabelText('Mot de passe'), 'faux{Enter}')
  expect((await screen.findByRole('alert')).textContent).toBe(
    'Email ou mot de passe incorrect.',
  )
  await souris.clear(screen.getByLabelText('Mot de passe'))
  await souris.type(screen.getByLabelText('Mot de passe'), 'juste{Enter}')
  await screen.findByRole('heading', { name: 'Bonjour, Ama' })
  expect(sessionStorage.getItem('jeton')).toBe('bon')

  await souris.click(screen.getByRole('button', { name: 'Se déconnecter' }))
  expect(screen.getByRole('heading', { name: 'Connexion' })).toBeTruthy()
  expect(sessionStorage.getItem('jeton')).toBeNull()
  expect(appels.at(-1)?.route).toBe('POST /deconnexion')
})

test('choisir son mot de passe avec un code', async () => {
  serveur['POST /mot-de-passe/code'] = () => [204]
  serveur['POST /mot-de-passe'] = (corps) =>
    (corps as { code: string }).code === '123456'
      ? [204]
      : [400, erreur('code_invalide', 'Code incorrect ou expiré.')]
  serveur['POST /connexion'] = () => [200, { jeton: 'bon', administrateur: AMA }]
  const appels = simulerLApi(serveur)
  const souris = userEvent.setup()
  render(<App />)

  await souris.click(screen.getByRole('button', { name: /Première connexion/ }))
  await souris.type(screen.getByLabelText('Adresse email'), AMA.email)
  await souris.click(screen.getByRole('button', { name: 'Envoyer le code' }))
  await screen.findByText(/un code vient de lui être envoyé/)

  await souris.type(screen.getByLabelText('Code reçu par email'), '12a')
  await souris.type(screen.getByLabelText('Nouveau mot de passe'), 'mon-mot-de-passe')
  const bouton = screen.getByRole('button', { name: 'Enregistrer et se connecter' })
  await souris.click(bouton)
  expect(screen.getByText('Le code contient 6 chiffres.')).toBeTruthy()
  await souris.type(screen.getByLabelText('Code reçu par email'), '0000')
  await souris.click(bouton)
  await screen.findByText('Code incorrect ou expiré.')
  await souris.clear(screen.getByLabelText('Code reçu par email'))
  await souris.type(screen.getByLabelText('Code reçu par email'), '123456')
  await souris.click(bouton)
  await screen.findByRole('heading', { name: 'Bonjour, Ama' })
  expect(appels.map((appel) => appel.route)).toContain('POST /mot-de-passe/code')
})

test('une session expirée ramène à la connexion', async () => {
  const { souris } = await ouvrir()
  await screen.findByText('Colis livrés')
  serveur['GET /parametres'] = () => [401, erreur('non_connecte', 'Vous devez être connecté.')]
  await souris.click(screen.getByRole('link', { name: /Paramètres/ }))
  await screen.findByText('Votre session est terminée. Reconnectez-vous.')
  expect(sessionStorage.getItem('jeton')).toBeNull()
})

test('statistiques : chiffres, graphique et période', async () => {
  const { appels, souris } = await ouvrir()
  await screen.findByText('Colis livrés')
  expect(screen.getByText('85 % des livraisons, 3 clients absents')).toBeTruthy()
  expect(screen.getByText(/ajoutez 2 min à la/)).toBeTruthy()
  // Sans survol, la meilleure journée est montrée ; les flèches parcourent les autres.
  expect(screen.getByText('12 colis livrés')).toBeTruthy()
  screen.getByRole('group', { name: /Graphique/ }).focus()
  await souris.keyboard('{ArrowRight}')
  expect(screen.getByText('5 colis livrés')).toBeTruthy()
  await souris.click(screen.getByRole('button', { name: 'Signalements' }))
  expect(screen.getByText('Rien à montrer sur cette période.')).toBeTruthy()

  await souris.click(screen.getByRole('button', { name: '7 jours' }))
  expect(appels.at(-1)?.route).toBe('GET /statistiques?periode=SEPT_JOURS')
})

test('serveur injoignable, puis de retour', async () => {
  serveur['GET /comptes-reperes'] = () => {
    throw new TypeError('Failed to fetch')
  }
  const { souris } = await ouvrir('comptes')
  await screen.findByText(/Le serveur ne répond pas/)
  serveur['GET /comptes-reperes'] = () => [200, []]
  await souris.click(screen.getByRole('button', { name: 'Réessayer' }))
  await screen.findByText('Aucun compte repéré')
})

test('comptes repérés : détail, suspendre, réactiver', async () => {
  const kossi: CompteRepere = {
    id: 'kossi',
    nom: 'Kossi',
    email: 'kossi@exemple.tg',
    engin: 'MOTO',
    statutCompte: 'ACTIF',
    motifSuspension: null,
    nombreContredits: 2,
    nombreSignalements: 5,
  }
  serveur['GET /comptes-reperes'] = () => [200, [{ ...kossi }]]
  serveur['GET /livreurs/kossi/signalements-contredits'] = () => [
    200,
    [
      {
        id: 's',
        type: 'VOIE_INTERDITE',
        enginConcerne: 'MOTO',
        horodatage: '2026-12-26T07:10:00Z',
        route: { nomVoie: null, traceGeoJson: { coordinates: [[[1.2228, 6.1319]]] } },
      },
    ],
  ]
  const decisions: Decision[] = []
  serveur['GET /livreurs/kossi/decisions'] = () => [200, [...decisions]]
  serveur['PUT /livreurs/kossi/suspension'] = (corps) => {
    const { motif } = corps as { motif: string }
    kossi.statutCompte = 'SUSPENDU'
    kossi.motifSuspension = motif
    const priseLe = '2026-12-26T08:00:00Z'
    decisions.unshift({ type: 'SUSPENSION', motif, priseLe, nomAdministrateur: 'Awa' })
    return [200, {}]
  }
  serveur['DELETE /livreurs/kossi/suspension'] = () => {
    kossi.statutCompte = 'ACTIF'
    kossi.motifSuspension = null
    const priseLe = '2026-12-26T09:00:00Z'
    decisions.unshift({ type: 'REACTIVATION', motif: null, priseLe, nomAdministrateur: 'Yao' })
    return [200, {}]
  }
  const { appels, souris } = await ouvrir('comptes')
  await souris.click(await screen.findByRole('button', { name: /Kossi/ }))
  await screen.findByText('Voie interdite aux motos')
  expect(screen.getByText('Rue sans nom')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Voir sur la carte' }).getAttribute('href')).toContain(
    'mlat=6.1319&mlon=1.2228',
  )

  await souris.click(screen.getByRole('button', { name: 'Suspendre' }))
  const fenetre = screen.getByRole('dialog')
  await souris.click(within(fenetre).getByRole('button', { name: 'Suspendre' }))
  expect(within(fenetre).getByText('Écrivez un motif.')).toBeTruthy()
  await souris.type(within(fenetre).getByLabelText('Motif'), 'Faux{Enter}signalements')
  await souris.click(within(fenetre).getByRole('button', { name: 'Suspendre' }))
  await screen.findByText('Compte de Kossi suspendu')
  expect(appels.find((appel) => appel.route.startsWith('PUT'))?.corps).toEqual({
    motif: 'Faux signalements',
  })
  await screen.findByText(/^Suspendu par Awa/)

  await souris.click(await screen.findByRole('button', { name: 'Réactiver' }))
  await screen.findByRole('button', { name: 'Suspendre' })
  await screen.findByText(/^Réactivé par Yao/)
  // Le motif n'est plus affiché plus haut : il se lit dans la décision.
  expect(screen.getByText(/^Suspendu par Awa.* : Faux signalements$/)).toBeTruthy()
})

test('paramètres : valeurs contrôlées puis enregistrées', async () => {
  serveur['PUT /parametres'] = (corps) => [200, corps]
  const { appels, souris } = await ouvrir('parametres')
  const seuil = await screen.findByLabelText('Valider un signalement')
  const enregistrer = screen.getByRole('button', { name: 'Enregistrer', hidden: true })

  await souris.clear(seuil)
  await souris.type(seuil, '1')
  expect(screen.getByText('Entrez un nombre entier de 2 à 20.')).toBeTruthy()
  expect(enregistrer.hasAttribute('disabled')).toBe(true)
  await souris.clear(seuil)
  await souris.type(seuil, '4')
  expect(screen.getByText(/quand 4 livreurs différents/)).toBeTruthy()

  const penalite = screen.getByLabelText("Pénalité d'embouteillage")
  await souris.clear(penalite)
  await souris.type(penalite, '1,8')
  await souris.click(screen.getByRole('button', { name: "Augmenter : Durée d'un arrêt" }))
  await souris.click(enregistrer)
  await screen.findByText('Paramètres enregistrés')
  expect(appels.at(-1)?.corps).toEqual({
    ...REGLAGES,
    seuilValidation: 4,
    facteurPenalite: 1.8,
    dureeArretMin: 6,
  })
  expect(screen.getByText('Modifications non enregistrées').closest('[inert]')).toBeTruthy()
})

test('administrateurs : ajouter et retirer', async () => {
  const membres: Membre[] = [{ ...AMA, enAttente: false }]
  serveur['GET /administrateurs'] = () => [200, [...membres]]
  serveur['POST /administrateurs'] = (corps) => {
    const { nom, email } = corps as Membre
    if (email === AMA.email) return [409, erreur('email_deja_pris', 'Déjà un accès.')]
    if (!email.includes('@')) {
      return [422, erreur('donnees_invalides', 'Invalide.', { email: 'Adresse non valide.' })]
    }
    membres.push({ id: 'kodjo', nom, email, enAttente: true })
    return [201, membres[1]]
  }
  serveur['DELETE /administrateurs/kodjo'] = () => {
    membres.pop()
    return [204]
  }
  const { souris } = await ouvrir('administrateurs')
  await screen.findByText('Vous')
  // Personne ne peut se retirer soi-même.
  expect(screen.queryByRole('button', { name: 'Retirer Ama' })).toBeNull()

  await souris.click(screen.getByRole('button', { name: 'Ajouter une personne' }))
  const email = screen.getByLabelText('Adresse email')
  await souris.type(screen.getByLabelText('Nom'), 'Kodjo')
  await souris.type(email, 'kodjo{Enter}')
  await screen.findByText('Adresse non valide.')
  await souris.clear(email)
  await souris.type(email, `${AMA.email}{Enter}`)
  await screen.findByText('Déjà un accès.')
  await souris.clear(email)
  await souris.type(email, 'kodjo@exemple.tg{Enter}')
  await screen.findByText('Invitation envoyée à kodjo@exemple.tg')

  await souris.click(await screen.findByRole('button', { name: 'Retirer Kodjo' }))
  await souris.click(screen.getByRole('button', { name: "Retirer l'accès" }))
  await waitFor(() => expect(screen.queryByText('Kodjo')).toBeNull())
})
