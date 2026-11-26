import type { Agent, RunState } from '../types'

interface Props {
  agents: Agent[]
  selectedId: string | null
  runs: Record<string, RunState | undefined>
  onSelect: (id: string) => void
}

function AgentButton({ agent, step, done, current, onSelect }: {
  agent: Agent
  step: string
  done: boolean
  current: boolean
  onSelect: () => void
}) {
  const n = agent.tools.length
  const meta = done ? 'Run on this plan' : n ? `${n} ${n === 1 ? 'tool' : 'tools'}` : 'No tools'
  const label = `${agent.pipeline_step ? `Step ${agent.pipeline_step}, ` : ''}${agent.name}, ${meta.toLowerCase()}`
  return (
    <button className="agent-item" aria-current={current} aria-label={label} onClick={onSelect}>
      <span className={`step${done ? ' done' : ''}${agent.builtin ? '' : ' custom'}`} aria-hidden="true">
        {step}
      </span>
      <span>
        <span className="name">{agent.name}</span>
        <span className="meta">{meta}</span>
      </span>
    </button>
  )
}

export default function AgentRail({ agents, selectedId, runs, onSelect }: Props) {
  const pipeline = agents.filter((a) => a.pipeline_step !== null)
  const custom = agents.filter((a) => a.pipeline_step === null)
  const isDone = (id: string) => runs[id]?.status === 'done'

  return (
    <nav className="rail" aria-label="Agents">
      <div className="group">
        <h2>Review pipeline</h2>
        <p>Each step builds on the one before it.</p>
        <ol className="pipeline">
          {pipeline.map((a) => (
            <li key={a.id}>
              <AgentButton
                agent={a}
                step={String(a.pipeline_step)}
                done={isDone(a.id)}
                current={a.id === selectedId}
                onSelect={() => onSelect(a.id)}
              />
            </li>
          ))}
        </ol>
      </div>
      {custom.length > 0 && (
        <div className="group">
          <h2>Your agents</h2>
          {custom.map((a) => (
            <AgentButton
              key={a.id}
              agent={a}
              step={a.name.charAt(0)}
              done={isDone(a.id)}
              current={a.id === selectedId}
              onSelect={() => onSelect(a.id)}
            />
          ))}
        </div>
      )}
    </nav>
  )
}
