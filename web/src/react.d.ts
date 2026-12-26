import 'react'

declare module 'react' {
  interface CSSProperties {
    // Variables CSS passées par l'attribut style.
    [variable: `--${string}`]: string | number | undefined
  }
}
