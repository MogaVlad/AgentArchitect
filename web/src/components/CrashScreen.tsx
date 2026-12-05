import { Component, type ErrorInfo, type ReactNode } from 'react'
import { clearSettings } from '../storage'

interface State {
  error: Error | null
}

/**
 * If the interface crashes, show what happened and a way out instead of a blank page.
 * Saved settings from an older version are the most likely cause, so resetting them is offered first.
 */
export default class CrashScreen extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('AgentArchitect crashed:', error, info.componentStack)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div className="crash" role="alert">
        <h1>AgentArchitect couldn't open</h1>
        <p>
          Something in the interface stopped working. Resetting the settings this browser saved for AgentArchitect (theme,
          last plan, side bars) usually fixes it. Your plans and agents aren't affected.
        </p>
        <div className="crash-actions">
          <button
            className="button primary inline"
            onClick={() => {
              clearSettings()
              window.location.reload()
            }}
          >
            Reset saved settings and reload
          </button>
          <button className="button" onClick={() => window.location.reload()}>
            Just reload
          </button>
        </div>
        <details>
          <summary>Technical details</summary>
          <pre>{error.message || String(error)}</pre>
        </details>
      </div>
    )
  }
}
