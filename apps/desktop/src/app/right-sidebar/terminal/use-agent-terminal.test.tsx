import { cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { requestTerminalFocus, resetTerminalFocusIntentForTests } from './focus-intent'
import { useAgentTerminal } from './use-agent-terminal'

const mocks = vi.hoisted(() => ({
  fit: vi.fn(),
  clearTextureAtlas: vi.fn(),
  terminalInstances: [] as Array<{
    dispose: ReturnType<typeof vi.fn>
    focus: ReturnType<typeof vi.fn>
    loadAddon: ReturnType<typeof vi.fn>
    open: ReturnType<typeof vi.fn>
    options: Record<string, unknown>
    refresh: ReturnType<typeof vi.fn>
    rows: number
    unicode: { activeVersion: string }
    write: ReturnType<typeof vi.fn>
  }>
}))

vi.mock('@/themes/context', () => ({
  useTheme: () => ({
    renderedMode: 'dark',
    theme: { terminal: {}, darkTerminal: {} },
    themeName: 'test-theme'
  })
}))

vi.mock('@xterm/xterm', () => ({
  Terminal: class Terminal {
    dispose = vi.fn()
    focus = vi.fn()
    loadAddon = vi.fn()
    open = vi.fn()
    options: Record<string, unknown>
    refresh = vi.fn()
    rows = 24
    unicode = { activeVersion: '' }
    write = vi.fn()

    constructor(options: Record<string, unknown>) {
      this.options = options
      mocks.terminalInstances.push(this)
    }
  }
}))

vi.mock('@xterm/addon-fit', () => ({
  FitAddon: class FitAddon {
    fit = mocks.fit
  }
}))

vi.mock('@xterm/addon-unicode11', () => ({ Unicode11Addon: class Unicode11Addon {} }))
vi.mock('@xterm/addon-web-links', () => ({ WebLinksAddon: class WebLinksAddon {} }))
vi.mock('@xterm/addon-webgl', () => ({
  WebglAddon: class WebglAddon {
    clearTextureAtlas = mocks.clearTextureAtlas
    dispose = vi.fn()
    onContextLoss = vi.fn()
  }
}))

class ResizeObserverMock {
  disconnect = vi.fn()
  observe = vi.fn()
  unobserve = vi.fn()
}

function AgentHarness({ active = true, id = 'agent-tab-1', procId = 'proc-1' }) {
  const { hostRef } = useAgentTerminal({ active, id, procId })

  return <div data-testid="host" ref={hostRef} />
}

describe('useAgentTerminal focus intent', () => {
  beforeEach(() => {
    resetTerminalFocusIntentForTests()
    mocks.fit.mockReset()
    mocks.clearTextureAtlas.mockReset()
    mocks.terminalInstances.length = 0
    vi.stubGlobal('ResizeObserver', ResizeObserverMock)
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => window.setTimeout(() => callback(0), 0))
    vi.stubGlobal('cancelAnimationFrame', (handle: number) => window.clearTimeout(handle))
    Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 640 })
    Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 360 })
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    resetTerminalFocusIntentForTests()
  })

  it('redraws an active agent terminal without stealing focus absent explicit intent', async () => {
    const composer = document.createElement('textarea')
    document.body.appendChild(composer)
    composer.focus()

    render(<AgentHarness />)

    await waitFor(() => expect(mocks.terminalInstances[0]?.refresh).toHaveBeenCalledWith(0, 23))

    expect(mocks.fit).toHaveBeenCalled()
    expect(mocks.clearTextureAtlas).toHaveBeenCalled()
    expect(mocks.terminalInstances[0]?.focus).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(composer)
  })

  it('focuses an agent terminal when selection records explicit terminal intent', async () => {
    requestTerminalFocus('agent-tab-1')

    render(<AgentHarness />)

    await waitFor(() => expect(mocks.terminalInstances[0]?.focus).toHaveBeenCalledTimes(1))
    expect(mocks.terminalInstances[0]?.refresh).toHaveBeenCalledWith(0, 24 - 1)
  })
})
