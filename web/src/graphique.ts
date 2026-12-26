import type { Activite } from './api.ts'

/** Graduations rondes, de zéro à au moins la plus grande valeur. */
export function graduer(maximum: number): number[] {
  const cible = Math.max(maximum, 1) / 4
  const puissance = 10 ** Math.floor(Math.log10(cible))
  const pas = Math.max(
    1,
    [1, 2, 5, 10].map((n) => n * puissance).find((n) => n >= cible) ?? 1,
  )
  const nombre = Math.ceil(Math.max(maximum, 1) / pas)
  return Array.from({ length: nombre + 1 }, (_, rang) => rang * pas)
}

const format = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat('fr-FR', { ...options, timeZone: 'UTC' })
const JOUR_SEUL = format({ day: 'numeric' })
const JOUR_SEMAINE = format({ weekday: 'short', day: 'numeric' })
const JOUR_ENTIER = format({ weekday: 'long', day: 'numeric', month: 'long' })
const MOIS_COURT = format({ month: 'short' })
const MOIS_ENTIER = format({ month: 'long', year: 'numeric' })

/** Nom complet d'une barre, pour la bulle et le tableau. */
export const nommer = ({ debut }: Activite, parMois: boolean) =>
  (parMois ? MOIS_ENTIER : JOUR_ENTIER).format(new Date(debut))

/** Texte sous une barre ; vide quand il n'y a pas la place pour toutes. */
export function etiqueter(activites: Activite[], rang: number, parMois: boolean): string {
  const ecart = Math.ceil(activites.length / 12)
  // Compté depuis la fin : la barre la plus récente est toujours nommée.
  if ((activites.length - 1 - rang) % ecart !== 0) return ''
  const jour = new Date(activites[rang].debut)
  if (parMois) return MOIS_COURT.format(jour)
  return (activites.length <= 7 ? JOUR_SEMAINE : JOUR_SEUL).format(jour)
}
