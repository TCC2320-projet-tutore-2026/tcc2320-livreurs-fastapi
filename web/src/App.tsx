import { useEffect, useRef, useState } from 'react'
import { ChartColumn, Check, Flag, LogOut, SlidersHorizontal, Users } from 'lucide-react'
import Administrateurs from './Administrateurs.tsx'
import type { Administrateur } from './api.ts'
import { appeler, lireJeton, oublierJeton, surveillerLaSession } from './api.ts'
import Comptes from './Comptes.tsx'
import { Attente } from './composants.tsx'
import Connexion from './Connexion.tsx'
import { Annonce, messageDe, useRubrique } from './outils.ts'
import Parametres from './Parametres.tsx'
import Statistiques from './Statistiques.tsx'

const RUBRIQUES = [
  { cle: 'statistiques', texte: 'Statistiques', Icone: ChartColumn, Page: Statistiques },
  { cle: 'comptes', texte: 'Comptes repérés', court: 'Comptes', Icone: Flag, Page: Comptes },
  { cle: 'parametres', texte: 'Paramètres', Icone: SlidersHorizontal, Page: Parametres },
  { cle: 'administrateurs', texte: 'Administrateurs', Icone: Users, Page: Administrateurs },
]

export default function App() {
  const [admin, setAdmin] = useState<Administrateur>()
  const [aRelire, setARelire] = useState(() => lireJeton() !== null)
  const [erreur, setErreur] = useState<string>()
  const [avis, setAvis] = useState<string>()

  useEffect(() => {
    surveillerLaSession(() => {
      oublierJeton()
      setAdmin(undefined)
      setARelire(false)
      setAvis('Votre session est terminée. Reconnectez-vous.')
    })
  }, [])

  useEffect(() => {
    if (!aRelire) return
    let actif = true
    appeler<Administrateur>('GET', '/moi').then(
      (profil) => {
        if (!actif) return
        setAdmin(profil)
        setARelire(false)
      },
      (cause: unknown) => actif && setErreur(messageDe(cause)),
    )
    return () => {
      actif = false
    }
  }, [aRelire])

  if (aRelire) {
    return (
      <main className="page seule">
        <Attente erreur={erreur} reessayer={() => window.location.reload()} />
      </main>
    )
  }
  if (!admin) {
    return (
      <Connexion
        avis={avis}
        entrer={(profil) => {
          setAvis(undefined)
          setAdmin(profil)
        }}
      />
    )
  }

  function sortir() {
    // Même sans réponse du serveur, ce navigateur oublie la session.
    appeler('POST', '/deconnexion').catch(() => {})
    oublierJeton()
    setAdmin(undefined)
    window.location.hash = ''
  }

  return <Espace admin={admin} sortir={sortir} />
}

function Espace({ admin, sortir }: { admin: Administrateur; sortir: () => void }) {
  const adresse = useRubrique()
  const rang = Math.max(
    0,
    RUBRIQUES.findIndex((rubrique) => rubrique.cle === adresse),
  )
  const { cle, Page } = RUBRIQUES[rang]
  const [message, setMessage] = useState<{ texte: string; numero: number }>()
  const numero = useRef(0)

  useEffect(() => {
    if (!message) return
    const minuteur = setTimeout(() => setMessage(undefined), 4000)
    return () => clearTimeout(minuteur)
  }, [message])

  return (
    <Annonce value={(texte) => setMessage({ texte, numero: ++numero.current })}>
      <header className="barre">
        <p className="titre-site">Administration</p>
        <nav
          className="choix navigation"
          aria-label="Rubriques"
          style={{ '--nombre': RUBRIQUES.length, '--rang': rang }}
        >
          {RUBRIQUES.map(({ cle: rubrique, texte, court, Icone }) => (
            <a
              key={rubrique}
              href={`#${rubrique}`}
              aria-current={rubrique === cle ? 'page' : undefined}
            >
              <Icone size={17} aria-hidden="true" />
              <span className={court && 'long'}>{texte}</span>
              {court && <span className="court">{court}</span>}
            </a>
          ))}
        </nav>
        <div className="profil">
          <span className="initiale" aria-hidden="true">
            {admin.nom.slice(0, 1).toUpperCase()}
          </span>
          <span className="nom">{admin.nom}</span>
          <button type="button" className="rond" aria-label="Se déconnecter" onClick={sortir}>
            <LogOut size={18} />
          </button>
        </div>
      </header>
      <main className="page" key={cle}>
        <Page admin={admin} />
      </main>
      <div className="annonces" role="status">
        {message && (
          <p key={message.numero}>
            <Check size={18} aria-hidden="true" />
            {message.texte}
          </p>
        )}
      </div>
    </Annonce>
  )
}
