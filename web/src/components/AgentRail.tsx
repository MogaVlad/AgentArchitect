import { BookOpen, Columns2, Plus } from 'lucide-react'
import type { Agent, RunState } from '../types'

export type LearnView = 'legacy' | 'compare'

interface Props {
  agents: Agent[]
  selectedId: string | null
  runs: Record<string, RunState | undefined>
  learnView: LearnView | null
  building: boolean
  onSelect: (id: string) => void
  onLearn: (view: LearnView) => void
  onNewAgent: () => void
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

export default function AgentRail({ agents, selectedId, runs, learnView, building, onSelect, onLearn, onNewAgent }: Props) {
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
                current={!learnView && !building && a.id === selectedId}
                onSelect={() => onSelect(a.id)}
              />
            </li>
          ))}
        </ol>
      </div>
      <div className="group">
        <h2>Your agents</h2>
        {custom.length === 0 && <p>Package a check you repeat into an agent of your own.</p>}
        {custom.map((a) => (
          <AgentButton
            key={a.id}
            agent={a}
            step={a.name.charAt(0)}
            done={isDone(a.id)}
            current={!learnView && !building && a.id === selectedId}
            onSelect={() => onSelect(a.id)}
          />
        ))}
        <button className="learn-item new-agent" aria-current={building} onClick={onNewAgent}>
          <Plus size={16} aria-hidden="true" /> New agent
        </button>
      </div>
      <div className="group learn">
        <h2>Learn the difference</h2>
        <p>See what agents add over a plain prompt.</p>
        <button className="learn-item" aria-current={learnView === 'legacy'} onClick={() => onLearn('legacy')}>
          <BookOpen size={16} aria-hidden="true" /> Plain prompting
        </button>
        <button className="learn-item" aria-current={learnView === 'compare'} onClick={() => onLearn('compare')}>
          <Columns2 size={16} aria-hidden="true" /> Prompt or agent
        </button>
      </div>
    </nav>
  )
}
