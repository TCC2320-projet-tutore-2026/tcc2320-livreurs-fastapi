import { expect, test } from 'vitest'
import type { Activite } from '../api.ts'
import { etiqueter, graduer, nommer } from '../graphique.ts'

test.each([
  [0, [0, 1]],
  [1, [0, 1]],
  [3, [0, 1, 2, 3]],
  [7, [0, 2, 4, 6, 8]],
  [25, [0, 10, 20, 30]],
  [80, [0, 20, 40, 60, 80]],
  [1234, [0, 500, 1000, 1500]],
])('gradue jusqu\'à %i', (maximum, attendu) => {
  expect(graduer(maximum)).toEqual(attendu)
})

const jours = (nombre: number): Activite[] =>
  Array.from({ length: nombre }, (_, rang) => ({
    debut: new Date(Date.UTC(2026, 10, 1 + rang)).toISOString().slice(0, 10),
    colisLivres: 0,
    tourneesTerminees: 0,
    signalementsRecus: 0,
  }))

test('nomme les barres', () => {
  const [premier] = jours(1)
  expect(nommer(premier, false)).toBe('dimanche 1 novembre')
  expect(nommer(premier, true)).toBe('novembre 2026')
})

test('n\'écrit qu\'une partie des dates quand il y en a beaucoup', () => {
  const trente = jours(30)
  const textes = trente.map((_, rang) => etiqueter(trente, rang, false))
  expect(textes.filter(Boolean)).toHaveLength(10)
  // Le jour le plus récent est toujours nommé.
  expect(textes.at(-1)).toBe('30')
  const sept = jours(7)
  expect(sept.every((_, rang) => etiqueter(sept, rang, false))).toBe(true)
})
