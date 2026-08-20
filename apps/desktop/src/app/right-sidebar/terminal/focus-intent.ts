import { atom } from 'nanostores'

export interface TerminalFocusIntent {
  id: string
  nonce: number
}

export const $terminalFocusIntent = atom<TerminalFocusIntent | null>(null)

let focusIntentNonce = 0

/**
 * Record that the next activation/redraw for this terminal is allowed to move
 * keyboard focus into xterm. Render-driven redraws must not call Terminal.focus().
 */
export function requestTerminalFocus(id: string | null): void {
  if (!id) {
    return
  }

  focusIntentNonce += 1
  $terminalFocusIntent.set({ id, nonce: focusIntentNonce })
}

export function requestActiveTerminalFocus(getActiveId: () => string | null): void {
  requestTerminalFocus(getActiveId())
}

/** Consume a one-shot explicit focus intent for the given terminal id. */
export function consumeTerminalFocusIntent(id: string): boolean {
  const intent = $terminalFocusIntent.get()

  if (intent?.id !== id) {
    return false
  }

  $terminalFocusIntent.set(null)

  return true
}

export function resetTerminalFocusIntentForTests(): void {
  focusIntentNonce = 0
  $terminalFocusIntent.set(null)
}
