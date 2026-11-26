import { useEffect, useState } from 'react'
import * as api from '../api'
import type { Comparison } from '../types'
import { AgentDefinitionBody } from './AgentDefinition'

interface Props {
  onOpenAgent: (agentId: string) => void
}

/** The same job done as a plain prompt and as an agent, side by side, with what changes. */
export default function CompareView({ onOpenAgent }: Props) {
  const [pairs, setPairs] = useState<Comparison[]>([])
  const [index, setIndex] = useState(1)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .getComparisons()
      .then(setPairs)
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  const pair = pairs[index] ?? pairs[0]

  return (
    <section className="learn-view" aria-labelledby="compare-title">
      <header className="learn-head">
        <h2 id="compare-title">Prompt or agent</h2>
        <p>The same job written two ways: as a prompt template you paste data into, and as an agent with typed inputs, rules and tools.</p>
        <label className="field inline-field">
          <span>Job</span>
          <select value={index} onChange={(e) => setIndex(Number(e.target.value))}>
            {pairs.map((p, i) => (
              <option key={p.agent.id} value={i}>
                {p.agent.name}
              </option>
            ))}
          </select>
        </label>
      </header>

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}

      {pair && (
        <div className="learn-body">
          <div className="compare-columns">
            <section>
              <h3>Prompt template</h3>
              <p className="column-sub">{pair.template.name}.md</p>
              <pre>{pair.template.text}</pre>
            </section>
            <section>
              <h3>Agent definition</h3>
              <p className="column-sub">{pair.agent.name}</p>
              <AgentDefinitionBody agent={pair.agent} />
            </section>
          </div>

          <section className="changes">
            <h3>What changes</h3>
            <ul>
              {pair.changes.map((c, i) => {
                const [head, ...rest] = c.split(': ')
                return (
                  <li key={i}>
                    {rest.length ? (
                      <>
                        <b>{head}.</b> {rest.join(': ')}
                      </>
                    ) : (
                      c
                    )}
                  </li>
                )
              })}
            </ul>
            <button className="button" onClick={() => onOpenAgent(pair.agent.id)}>
              Open {pair.agent.name}
            </button>
          </section>
        </div>
      )}
    </section>
  )
}
