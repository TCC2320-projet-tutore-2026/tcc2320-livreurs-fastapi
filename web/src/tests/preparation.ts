import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// jsdom ne sait pas ouvrir une fenêtre <dialog>.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true
}
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.open = false
  this.dispatchEvent(new Event('close'))
}

afterEach(() => {
  cleanup()
  sessionStorage.clear()
  window.location.hash = ''
  vi.unstubAllGlobals()
})
