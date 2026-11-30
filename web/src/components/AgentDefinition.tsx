import { X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { Agent } from '../types'
import { toolName } from '../wording'

/** An agent's definition in plain sections: what it does, what goes in and out, its rules and tools. */
export function AgentDefinitionBody({ agent }: { agent: Agent }) {
  const raw = Object.fromEntries(Object.entries(agent).filter(([k]) => k !== 'builtin' && k !== 'pipeline_step'))
  return (
    <div className="definition">
      <section>
        <h4>Goal</h4>
        <p>{agent.goal}</p>
      </section>
      <section>
        <h4>Inputs</h4>
        <ul>
          {agent.inputs.map((i) => (
            <li key={i.name}>
              <b>{i.name}</b> <span className="type">{i.type}</span>
              {i.description && <span className="desc"> {i.description}</span>}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h4>Outputs</h4>
        <ul>
          {agent.outputs.map((o) => (
            <li key={o.name}>
              <b>{o.name}</b> <span className="type">{o.type}</span>
              {o.description && <span className="desc"> {o.description}</span>}
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h4>Rules it follows</h4>
        {agent.constraints.length ? (
          <ol>
            {agent.constraints.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ol>
        ) : (
          <p>None.</p>
        )}
      </section>
      <section>
        <h4>Tools it can use</h4>
        {agent.tools.length ? (
          <ul>
            {agent.tools.map((t) => (
              <li key={t}>
                {toolName(t).replace(/^the /, '').replace(/^./, (c) => c.toUpperCase())} <span className="type">{t}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>None. It answers from the model alone.</p>
        )}
      </section>
      <section>
        <h4>Conversation</h4>
        <p>
          {agent.conversational
            ? agent.conversation_guidelines || 'You can ask follow-up questions after a run.'
            : 'Single answer. There are no follow-up questions.'}
        </p>
      </section>
      <details>
        <summary>Show the raw definition (JSON)</summary>
        <pre>{JSON.stringify(raw, null, 2)}</pre>
      </details>
    </div>
  )
}

/** The definition as a dialog, opened from an agent's panel. */
export default function AgentDefinitionDialog({ agent, onClose }: { agent: Agent; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (d && !d.open) d.showModal()
  }, [])
  return (
    <dialog ref={ref} className="definition-dialog" aria-labelledby="definition-title" onClose={onClose}>
      <header>
        <div>
          <h3 id="definition-title">{agent.name}</h3>
          <p>{agent.builtin ? 'Built-in agent' : 'Agent you created'}, {agent.category}</p>
        </div>
        <button className="icon-button" aria-label="Close" autoFocus onClick={() => ref.current?.close()}>
          <X size={18} />
        </button>
      </header>
      <AgentDefinitionBody agent={agent} />
    </dialog>
  )
}
