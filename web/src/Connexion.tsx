import { useState } from 'react'
import type { SubmitEvent } from 'react'
import type { Administrateur } from './api.ts'
import { appeler, garderJeton } from './api.ts'
import { Alerte, Champ, ErreurEnvoi, Trajet } from './composants.tsx'
import { useEnvoi } from './outils.ts'

type Etape = 'connexion' | 'demande' | 'code'

const TITRES: Record<Etape, string> = {
  connexion: 'Connexion',
  demande: 'Recevoir un code',
  code: 'Choisir un mot de passe',
}

export default function Connexion(props: {
  avis?: string
  entrer: (admin: Administrateur) => void
}) {
  const [etape, setEtape] = useState<Etape>('connexion')
  const [email, setEmail] = useState('')
  const [motDePasse, setMotDePasse] = useState('')
  const [code, setCode] = useState('')
  const [codeDemande, setCodeDemande] = useState(false)
  const [vide, setVide] = useState<Record<string, string>>({})
  const { enCours, erreur, envoyer, oublierErreur } = useEnvoi()
  const champs = { ...erreur?.champs, ...vide }

  function aller(suivante: Etape) {
    setVide({})
    oublierErreur()
    setMotDePasse('')
    setCode('')
    setEtape(suivante)
  }

  async function entrer() {
    const { jeton, administrateur } = await appeler<{
      jeton: string
      administrateur: Administrateur
    }>('POST', '/connexion', { email: email.trim(), motDePasse })
    garderJeton(jeton)
    props.entrer(administrateur)
  }

  function valider(evenement: SubmitEvent) {
    evenement.preventDefault()
    const manquants: Record<string, string> = {}
    if (!email.trim()) manquants.email = 'Entrez votre adresse email.'
    if (etape !== 'demande' && !motDePasse) {
      manquants.motDePasse = 'Entrez votre mot de passe.'
    }
    if (etape === 'code' && !/^\d{6}$/.test(code)) {
      manquants.code = 'Le code contient 6 chiffres.'
    }
    setVide(manquants)
    if (Object.keys(manquants).length > 0) return

    void envoyer(async () => {
      if (etape === 'connexion') return entrer()
      if (etape === 'demande') {
        await appeler('POST', '/mot-de-passe/code', { email: email.trim() })
        setCodeDemande(true)
        return aller('code')
      }
      await appeler('POST', '/mot-de-passe', { email: email.trim(), code, motDePasse })
      await entrer()
    })
  }

  return (
    <main className="connexion">
      <section className="saisie">
        <form key={etape} onSubmit={valider} noValidate>
          <h1>{TITRES[etape]}</h1>
          {etape === 'connexion' && (
            <p className="intro">Cette page est réservée aux membres du groupe.</p>
          )}
          {etape === 'demande' && (
            <p className="intro">
              Il sert à choisir votre mot de passe, la première fois ou après un oubli.
            </p>
          )}
          {etape === 'code' && codeDemande && (
            <p className="intro">
              Si {email.trim()} a un accès, un code vient de lui être envoyé. Il est valable
              15 minutes.
            </p>
          )}
          {props.avis && etape === 'connexion' && !erreur && <Alerte>{props.avis}</Alerte>}
          <Champ
            libelle="Adresse email"
            type="email"
            autoComplete="username"
            autoFocus={etape !== 'code'}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            erreur={champs.email}
          />
          {etape === 'code' && (
            <Champ
              libelle="Code reçu par email"
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              maxLength={6}
              className="code"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              erreur={champs.code}
            />
          )}
          {etape !== 'demande' && (
            <Champ
              libelle={etape === 'code' ? 'Nouveau mot de passe' : 'Mot de passe'}
              type="password"
              autoComplete={etape === 'code' ? 'new-password' : 'current-password'}
              aide={etape === 'code' ? '8 caractères au moins.' : undefined}
              value={motDePasse}
              onChange={(e) => setMotDePasse(e.target.value)}
              erreur={champs.motDePasse}
            />
          )}
          <ErreurEnvoi erreur={erreur} />
          <button type="submit" className="bouton principal" disabled={enCours}>
            {etape === 'connexion' && 'Se connecter'}
            {etape === 'demande' && 'Envoyer le code'}
            {etape === 'code' && 'Enregistrer et se connecter'}
          </button>
          <div className="liens">
            {etape === 'connexion' && (
              <button type="button" className="lien" onClick={() => aller('demande')}>
                Première connexion ou mot de passe oublié
              </button>
            )}
            {etape === 'demande' && (
              <button
                type="button"
                className="lien"
                onClick={() => {
                  setCodeDemande(false)
                  aller('code')
                }}
              >
                J'ai déjà un code
              </button>
            )}
            {etape === 'code' && (
              <button type="button" className="lien" onClick={() => aller('demande')}>
                Demander un autre code
              </button>
            )}
            {etape !== 'connexion' && (
              <button type="button" className="lien" onClick={() => aller('connexion')}>
                Revenir à la connexion
              </button>
            )}
          </div>
        </form>
      </section>
      <aside className="decor">
        <Trajet />
        <p>Des tournées plus courtes pour les livreurs de Lomé.</p>
      </aside>
    </main>
  )
}
