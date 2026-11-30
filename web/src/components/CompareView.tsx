import { ArrowRight, Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import * as api from '../api'
import type { Comparison } from '../types'
import { AgentDefinitionBody } from './AgentDefinition'
import TemplateText from './TemplateText'

interface Props {
  onOpenAgent: (agentId: string) => void
  onTryPrompt: (templateName: string) => void
}

/** "Structured I/O: Legacy expects …" → heading and text. */
function splitChange(c: string): [string | null, string] {
  const at = c.indexOf(': ')
  return at > 0 && at < 40 ? [c.slice(0, at), c.slice(at + 2)] : [null, c]
}

/** The same job done as a plain prompt and as an agent, side by side, with what changes. */
export default function CompareView({ onOpenAgent, onTryPrompt }: Props) {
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
        <div className="learn-head-inner">
          <span className="kicker">Learn the difference</span>
          <h2 id="compare-title">Prompt or agent</h2>
          <p>
            The same job written two ways: as a prompt template that you paste data into, and as an agent with typed inputs,
            rules and tools. Pick a job to compare them.
          </p>
          <div className="job-picker" role="group" aria-label="Job">
            {pairs.map((p, i) => (
              <button key={p.agent.id} className="job-button" aria-pressed={p === pair} onClick={() => setIndex(i)}>
                <span className="step" aria-hidden="true">
                  {p.agent.pipeline_step ?? i + 1}
                </span>
                {p.agent.name}
              </button>
            ))}
          </div>
        </div>
      </header>

      {error && (
        <p className="error-text learn-body" role="alert">
          {error}
        </p>
      )}

      {pair && (
        <div className="learn-body">
          <section aria-labelledby="changes-title">
            <h3 id="changes-title" className="section-title">
              What the agent adds
            </h3>
            <ol className="change-cards">
              {pair.changes.map((c, i) => {
                const [head, text] = splitChange(c)
                return (
                  <li key={i} className="change-card">
                    <span className="change-no" aria-hidden="true">
                      {String(i + 1).padStart(2, '0')}
                    </span>
                    {head && <h4>{head}</h4>}
                    <p>{text}</p>
                  </li>
                )
              })}
            </ol>
          </section>

          <section aria-labelledby="side-title">
            <h3 id="side-title" className="section-title">
              Side by side
            </h3>
            <div className="compare-columns">
              <article className="compare-sheet">
                <header className="sheet-strip">
                  <span className="sheet-letter" aria-hidden="true">
                    A
                  </span>
                  <span>
                    <span className="tb-label">Prompt template</span>
                    <b>{pair.template.name}.md</b>
                  </span>
                </header>
                <p className="sheet-note">
                  Plain text. The engineer pastes the data over the marked slot and reads the answer.
                </p>
                <TemplateText text={pair.template.text} />
                <div className="sheet-actions">
                  <button className="button" onClick={() => onTryPrompt(pair.template.name)}>
                    Try it as a plain prompt <ArrowRight size={16} aria-hidden="true" />
                  </button>
                </div>
              </article>

              <article className="compare-sheet">
                <header className="sheet-strip">
                  <span className="sheet-letter" aria-hidden="true">
                    B
                  </span>
                  <span>
                    <span className="tb-label">Agent definition</span>
                    <b>{pair.agent.name}</b>
                  </span>
                </header>
                <p className="sheet-note">Typed inputs and outputs, written rules, and tools that measure the plan.</p>
                <AgentDefinitionBody agent={pair.agent} />
                <div className="sheet-actions">
                  <button className="button primary inline" onClick={() => onOpenAgent(pair.agent.id)}>
                    <Play size={16} aria-hidden="true" /> Open {pair.agent.name}
                  </button>
                </div>
              </article>
            </div>
          </section>
        </div>
      )}
    </section>
  )
}
