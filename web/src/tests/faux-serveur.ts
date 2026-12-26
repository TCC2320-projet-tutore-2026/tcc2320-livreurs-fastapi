import { vi } from 'vitest'

type Reponse = [statut: number, corps?: unknown]
type Traitement = (corps: unknown, jeton: string | null) => Reponse

/** Remplace l'API. Chaque clé est « MÉTHODE /chemin », sous /administration. */
export function simulerLApi(routes: Record<string, Traitement>) {
  const appels: { route: string; corps: unknown }[] = []
  vi.stubGlobal('fetch', (adresse: string, options: RequestInit) => {
    const route = `${options.method} ${new URL(adresse).pathname.replace('/administration', '')}`
    const corps: unknown = options.body ? JSON.parse(options.body as string) : undefined
    const entetes = options.headers as Record<string, string>
    appels.push({ route: route + new URL(adresse).search, corps })
    const traitement = routes[route]
    if (!traitement) throw new Error(`Route non prévue : ${route}`)
    const [statut, contenu] = traitement(corps, entetes.Authorization ?? null)
    return Promise.resolve(
      new Response(contenu === undefined ? null : JSON.stringify(contenu), { status: statut }),
    )
  })
  return appels
}

export const erreur = (code: string, message: string, champs = {}) => ({ code, message, champs })
